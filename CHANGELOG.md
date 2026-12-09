# Changelog

Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- Repository skeleton: README, CLAUDE.md, `.env.example`, `.gitignore`, `.gitattributes` (VIS-24).
- Migration `20261207000001_create_cars_schema`: locations, companies, cars, reservations. Double booking is blocked in the database by the exclusion constraint `reservations_no_overlap` (btree_gist, half-open date ranges, CONFIRMED rows only); rentals are limited to 1–30 days (VIS-24).
- Deterministic synthetic data generator (`db/seed/generate.py`, 300 cars / 500 reservations in dev, 3,000 / 5,000 with `--full`) and invariant checks (`db/seed/validate.sql`) (VIS-24).
