"""Extract the fuel CSV's US city coordinates from a GeoNames US.zip dump."""

import argparse
import csv
import sys
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from trips.stations import US_STATES, city_key


def city_names(name):
    yield name
    for short, long in (("st ", "saint "), ("ft ", "fort "), ("mt ", "mount ")):
        if name.lower().replace(".", "").startswith(short):
            yield long + name.replace(".", "")[len(short):]


def build(archive, prices, output):
    with prices.open(encoding="utf-8-sig", newline="") as file:
        requested = {}
        for row in csv.DictReader(file):
            city, state = row["City"].strip(), row["State"].strip().upper()
            if state in US_STATES:
                requested.setdefault(city_key(city, state), city)
    aliases = {}
    for key, city in requested.items():
        for alias in city_names(city):
            aliases.setdefault(city_key(alias, key[1]), []).append(key)

    matches = {}
    with ZipFile(archive) as dump, dump.open("US.txt") as file:
        for raw in file:
            fields = raw.decode("utf-8").rstrip("\r\n").split("\t")
            if fields[6] != "P" or fields[7] in {"PPLH", "PPLQ", "PPLW", "PPLX", "PPLCH"}:
                continue
            geoname_id, name, ascii_name, alternate_names, lat, lon = fields[:6]
            state = fields[10]
            population = int(fields[14] or 0)
            for rank, names in ((2, (name, ascii_name)), (1, alternate_names.split(","))):
                for label in filter(None, names):
                    for key in aliases.get(city_key(label, state), ()):
                        score = rank, population, -int(geoname_id)
                        if key not in matches or score > matches[key][0]:
                            matches[key] = score, lat, lon, geoname_id

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["city", "state", "lat", "lon", "geonames_id"])
        for key, (_, lat, lon, geoname_id) in sorted(matches.items()):
            writer.writerow([requested[key], key[1], lat, lon, geoname_id])
    missing = sorted((requested[key], key[1]) for key in requested.keys() - matches.keys())
    print(f"Matched {len(matches)}/{len(requested)} US city/state keys.")
    if missing:
        print("Unmatched:", ", ".join(f"{city} ({state})" for city, state in missing))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--prices", type=Path, default=ROOT / "fuel-prices-for-be-assessment.csv")
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "station-cities.csv")
    args = parser.parse_args()
    build(args.archive, args.prices, args.output)
