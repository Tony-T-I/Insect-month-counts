// Reads the iNaturalist open data and keeps, for every confirmed insect record, only the species, the place to a
// hundredth of a degree, and the month. The big file (14 GB) is read as it downloads and is never stored.
//
//	go run . FOLDER
//
// Writes to FOLDER: obs0.bin to obs2.bin (9 bytes for each record), names.tsv (number and name of every insect species)
// and source.json (the date of the data).
package main

import (
	"bufio"
	"bytes"
	"encoding/binary"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"math"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/klauspost/compress/gzip"
)

const (
	base    = "https://inaturalist-open-data.s3.amazonaws.com/"
	insects = "372739" // Hexapoda on iNaturalist: insects, springtails and their relatives
	workers = 3
	tries   = 50
)

// download reads a file on the web from start to end. When the connection drops it goes on where it was, and it
// fails if the file was replaced in the meantime.
type download struct {
	url, etag string
	at, size  int64
	date      time.Time
	body      io.ReadCloser
}

func open(name string) *download {
	res, err := http.Head(base + name)
	if err != nil {
		log.Fatal(err)
	}
	res.Body.Close()
	date, err := http.ParseTime(res.Header.Get("Last-Modified"))
	if res.StatusCode != 200 || res.ContentLength <= 0 || err != nil {
		log.Fatalf("%s: status %d, %d bytes, date %v", name, res.StatusCode, res.ContentLength, err)
	}
	return &download{url: base + name, etag: res.Header.Get("ETag"), size: res.ContentLength, date: date}
}

func (d *download) Read(p []byte) (int, error) {
	for try := 0; d.at < d.size; try++ {
		if try > tries {
			return 0, fmt.Errorf("gave up on %s at byte %d", d.url, d.at)
		}
		if d.body == nil {
			req, _ := http.NewRequest("GET", d.url, nil)
			req.Header.Set("Range", fmt.Sprintf("bytes=%d-", d.at))
			req.Header.Set("If-Match", d.etag)
			res, err := http.DefaultClient.Do(req)
			if err != nil {
				time.Sleep(3 * time.Second)
				continue
			}
			if res.StatusCode == http.StatusPreconditionFailed {
				res.Body.Close()
				return 0, fmt.Errorf("%s was replaced while it was read; run again", d.url)
			}
			if res.StatusCode != http.StatusPartialContent {
				res.Body.Close()
				time.Sleep(3 * time.Second)
				continue
			}
			d.body = res.Body
		}
		n, err := d.body.Read(p)
		d.at += int64(n)
		if err != nil {
			d.body.Close()
			d.body = nil
		}
		if n > 0 {
			return n, nil
		}
	}
	return 0, io.EOF
}

// rows calls work for every line but the first, on several processors. A file that is cut short or damaged is an error.
func rows(d *download, work func(worker int, row []byte)) {
	z, err := gzip.NewReader(bufio.NewReaderSize(d, 1<<22))
	if err != nil {
		log.Fatal(err)
	}
	blocks := make(chan []byte, 8)
	var wait sync.WaitGroup
	for w := 0; w < workers; w++ {
		wait.Add(1)
		go func() {
			defer wait.Done()
			for block := range blocks {
				for len(block) > 0 {
					end := bytes.IndexByte(block, '\n')
					if end < 0 {
						work(w, block)
						break
					}
					work(w, block[:end])
					block = block[end+1:]
				}
			}
		}()
	}
	var left []byte
	start, told, first := time.Now(), time.Now(), true
	for done := false; !done; {
		block := make([]byte, len(left)+8<<20)
		n := copy(block, left)
		for n < len(block) && !done {
			k, err := z.Read(block[n:])
			n += k
			if err == io.EOF {
				done = true
			} else if err != nil {
				log.Fatal(err)
			}
		}
		block = block[:n]
		if first {
			block = block[bytes.IndexByte(block, '\n')+1:]
			first = false
		}
		cut := len(block)
		if !done {
			cut = bytes.LastIndexByte(block, '\n') + 1
		}
		left = append([]byte(nil), block[cut:]...)
		blocks <- block[:cut]
		if time.Since(told) > 30*time.Second {
			told = time.Now()
			log.Printf("%.1f of %.1f GB after %.0f s", float64(d.at)/1e9, float64(d.size)/1e9, time.Since(start).Seconds())
		}
	}
	close(blocks)
	wait.Wait()
	if d.at != d.size {
		log.Fatalf("read %d of %d bytes", d.at, d.size)
	}
}

// insectSpecies gives the species for every insect species and everything below one, and the names of the species.
func insectSpecies() (map[uint32]uint32, map[uint32]string) {
	type taxon struct{ ancestry, rank, name string }
	taxa := map[uint32]taxon{}
	var lock sync.Mutex
	rows(open("taxa.csv.gz"), func(_ int, row []byte) { // taxon_id, ancestry, rank_level, rank, name, active
		c := strings.Split(string(row), "\t")
		if len(c) < 6 || c[5] != "true" || !strings.Contains("/"+c[1]+"/", "/"+insects+"/") {
			return
		}
		id, err := strconv.ParseUint(c[0], 10, 32)
		if err != nil {
			return
		}
		lock.Lock()
		taxa[uint32(id)] = taxon{c[1], c[3], c[4]}
		lock.Unlock()
	})
	species, names := map[uint32]uint32{}, map[uint32]string{}
	for id, t := range taxa {
		if t.rank == "species" {
			species[id], names[id] = id, t.name
			continue
		}
		for _, a := range strings.Split(t.ancestry, "/") {
			n, _ := strconv.ParseUint(a, 10, 32)
			if taxa[uint32(n)].rank == "species" {
				species[id] = uint32(n)
			}
		}
	}
	return species, names
}

func create(path string) (*bufio.Writer, func()) {
	f, err := os.Create(path)
	if err != nil {
		log.Fatal(err)
	}
	w := bufio.NewWriterSize(f, 1<<20)
	return w, func() {
		if err := w.Flush(); err != nil {
			log.Fatal(err)
		}
		if err := f.Close(); err != nil {
			log.Fatal(err)
		}
	}
}

func main() {
	if len(os.Args) != 2 {
		log.Fatal("give the folder to write to")
	}
	folder := os.Args[1]
	species, names := insectSpecies()
	log.Printf("%d insect species", len(names))
	if len(names) < 100_000 {
		log.Fatal("too few species: the list of names must have changed")
	}
	list, done := create(filepath.Join(folder, "names.tsv"))
	for id, name := range names {
		fmt.Fprintf(list, "%d\t%s\n", id, name)
	}
	done()

	var out [workers]*bufio.Writer
	var finish [workers]func()
	var kept [workers]int
	for i := range out {
		out[i], finish[i] = create(filepath.Join(folder, fmt.Sprintf("obs%d.bin", i)))
	}
	source := open("observations.csv.gz")
	// observation_uuid, observer_id, latitude, longitude, positional_accuracy, taxon_id, quality_grade, observed_on
	rows(source, func(w int, row []byte) {
		c := bytes.Split(row, []byte{'\t'})
		if len(c) < 8 || string(c[6]) != "research" || len(c[7]) < 7 {
			return
		}
		id, err := strconv.ParseUint(string(c[5]), 10, 32)
		s, ok := species[uint32(id)]
		if err != nil || !ok {
			return
		}
		lat, e1 := strconv.ParseFloat(string(c[2]), 64)
		lon, e2 := strconv.ParseFloat(string(c[3]), 64)
		month, e3 := strconv.Atoi(string(c[7][5:7]))
		if e1 != nil || e2 != nil || e3 != nil || month < 1 || month > 12 || math.Abs(lat) > 90 || math.Abs(lon) > 180 {
			return
		}
		var b [9]byte
		binary.LittleEndian.PutUint32(b[:], s)
		binary.LittleEndian.PutUint16(b[4:], uint16(int16(math.Floor(lat*100))))
		binary.LittleEndian.PutUint16(b[6:], uint16(int16(math.Floor(lon*100))))
		b[8] = byte(month)
		out[w].Write(b[:])
		kept[w]++
	})
	total := 0
	for i := range out {
		finish[i]()
		total += kept[i]
	}
	log.Printf("%d confirmed insect records", total)
	js, _ := json.Marshal(map[string]string{"date": source.date.UTC().Format("2006-01-02")})
	if err := os.WriteFile(filepath.Join(folder, "source.json"), js, 0o644); err != nil {
		log.Fatal(err)
	}
}
