# Insect month counts

How many confirmed records each insect species has on [iNaturalist](https://www.inaturalist.org), by month and by squares of about 5 km, for the whole world, in one file of about 40 MB. A field app downloads it to show, without internet, which insects are recorded nearby and when.

**Download:** [the newest file](../../releases/latest)

- `insect-months.bin`: the counts
- `latest.json`: the date of the data, the size of the file and its checksum

## How it stays up to date

GitHub runs [a job](.github/workflows/counts.yml) on the 5th of every month. When iNaturalist's data is about three months newer than the last file, it reads all of it, counts the insects, checks the result and publishes a new release. In the other months it only adds a line to `checks.txt`. If something is wrong, nothing is published and the last file stays.

To run it by hand: **Actions**, then **Rebuild the counts**, then **Run workflow**.

## What is in the folder `build`

| File | What it does |
| --- | --- |
| `due.py` | Decides whether it is time for a new file |
| `read.go` | Reads the 14 GB of iNaturalist's open data and keeps the confirmed insect records |
| `pack.py` | Counts them and packs the counts; the format is described at the top |
| `check.py` | Reads the finished file back and stops the job if something is wrong |

## About the data

The source is the [iNaturalist Open Data](https://github.com/inaturalist/inaturalist-open-data) collection on Amazon Web Services: research grade records with a photo that may be shared. It does not have every record on iNaturalist. "Insect" means Hexapoda, so springtails and their relatives count too. Places are as iNaturalist publishes them, which means that the places of threatened species are already blurred.

People photograph showy insects more than small ones, so a count says how often a species was recorded, not how common it is.
