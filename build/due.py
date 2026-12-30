"""Says whether it is time for a new counts file: python3 due.py PREVIOUS_LATEST.JSON

Yes when nothing is published yet, or when iNaturalist's data is at least 80 days newer than what is published. The job asks
every month, so a rebuild comes about every three months, and one that failed is tried again a month later."""
import json, pathlib, sys, urllib.request
from datetime import date
from email.utils import parsedate_to_datetime

DAYS = 80
SOURCE = 'https://inaturalist-open-data.s3.amazonaws.com/observations.csv.gz'


def due(published, data):
    return published is None or (data - published).days >= DAYS


if __name__ == '__main__':
    path = pathlib.Path(sys.argv[1])
    published = date.fromisoformat(json.loads(path.read_text())['date']) if path.exists() else None
    with urllib.request.urlopen(urllib.request.Request(SOURCE, method='HEAD'), timeout=60) as r:
        data = parsedate_to_datetime(r.headers['Last-Modified']).date()
    print(f'published: {published}, iNaturalist: {data}', file=sys.stderr)
    print('due=true' if due(published, data) else 'due=false')
