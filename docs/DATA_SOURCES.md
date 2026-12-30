# Data sources

**Site.** PVDAQ system 2107, a ground-mounted array at a farm in Arbuckle, California: 38.996306, −122.134111. 2,880 modules of 310 W (892.8 kWp), 24 ABB TRIO-27.6 inverters (662.4 kW nominal), fixed at 25° facing south.

| | Meter and ground sensors | NASA POWER | NSRDB |
|---|---|---|---|
| Provider | US National Renewable Energy Laboratory, PVDAQ, 2023 Solar Data Prize files | NASA Langley Research Center | National Renewable Energy Laboratory |
| Kind | Measured at the plant | Irradiance from satellites (CERES SYN1deg); weather from the MERRA-2 reanalysis | Irradiance from GOES satellites; weather from MERRA-2 |
| Used | AC power, plane irradiance, air temperature, wind | GHI, temperature and wind at 2 m | GHI, DNI, DHI, clear-sky GHI, temperature, wind, fill flag |
| Sampling | 15 min (meter, weather), 5 min (irradiance) | 1 hour | 30 min |
| Units | kW, W/m², °F, mph | Wh/m² per hour, °C, m/s | W/m², °C, m/s |
| Cell size | A point | 1° for irradiance (about 87 by 111 km here); 0.5° by 0.625° for weather | About 4 km |
| Distance from plant to cell centre | 0 | 63.7 km; 22.4 km | 1.6 km |
| Period used | January 2019 to October 2023 | same | same |
| Licence | CC BY 4.0 | Open; NASA asks for acknowledgement | CC BY 3.0 US |
| Live? | No, archive only | Archive with a delay | Archive, by year |

## Addresses

- PVDAQ: <https://data.openei.org/submissions/4568>, doi:10.25984/1846021. Meter, irradiance and environment files are in `https://oedi-data-lake.s3.amazonaws.com/pvdaq/2023-solar-data-prize/2107_OEDI/data/`.
- NASA POWER: <https://power.larc.nasa.gov/>. The exact hourly request is in `scripts/data_tools.py`.
- NSRDB: <https://registry.opendata.aws/nrel-pds-nsrdb/>, files `s3://nrel-pds-nsrdb/GOES/aggregated/v4.0.0/nsrdb_<year>.h5`, cell 141369.
- Forecasts: <https://open-meteo.com/> (CC BY 4.0, free for non-commercial use, no key).
- Map outline: Natural Earth, public domain. Optional street map: OpenStreetMap contributors, ODbL, loaded only when switched on.

**Attribution.** Deline et al. (2021), PVDAQ Public Datasets, doi:10.25984/1846021. Sengupta et al. (2018), doi:10.1016/j.rser.2018.03.003. "These data were obtained from the NASA Langley Research Center POWER Project funded through the NASA Earth Science Directorate Applied Science Program."

## Data added for protocol 2

| | Blind period, same plant | Second plant |
|---|---|---|
| Source | PVDAQ 2107 files of 2024 and 2025; NASA POWER; NSRDB v4 | PVDAQ 9068; NASA POWER |
| Place | Arbuckle, California | Kersey, Colorado (40.3864, −104.5512) |
| Plant | as above | 4,737.6 kWp CdTe on single-axis trackers, 3,820 kW AC |
| Period | 1 January 2024 to 30 December 2025 | January 2018 to October 2023 |
| Hours | 17,520; 12,632 with every source, 8,440 of them in daylight | 51,119; 51,109 with a meter reading |
| File | `data/verified/blind_2024_2025.csv.gz` | `data/verified/plant_9068.csv.gz` |

**Reading the 2024 and 2025 files.** The provider changed the format in 2025: sensor files are labelled in UTC, and irradiance changes from 5 to 15 minutes on 2 November 2024. The meter file does not name its clock. It overlaps the older file by 15,206 readings, which are 100% identical when the labels are read as plant time and 0.02% when read as UTC. Irradiance and wind overlap exactly; temperature agrees in 91% of labels, with a mean difference of 0.5 °F.

**Plant 9068.** Its clock was checked with its own light sensor: the daily centre of light falls at solar noon only for Denver time. One of its two light sensors read zero from 2019 to 2022 and the other failed in 2022, while the meter worked. Its irradiance is therefore not used, and it is a real example of the problem this project studies.

**Checked and not used.** Plant 2105 (Maui): its published meter does not follow its own light sensor (correlation −0.05). Plant 7333: yearly files of 1 to 3.7 GB, too large for this laptop.

Build both files again with `scripts/fetch_independent_data.py` and `scripts/build_independent_data.py` (internet, needs `backend/requirements-prep.txt`).

## Limits

- **Ground sensors.** No calibration certificate is published. One sensor stands for the whole array, and it is missing in 37% of all hours (4% of daylight hours).
- **NASA POWER.** One value describes thousands of square kilometres. Local clouds disappear. DNI and DHI had to be estimated.
- **NSRDB.** Finer, but still an estimate of the surface from space. In 2022, 36% of daylight hours contained a sample that the provider filled.
- NASA and NSRDB weather both come from MERRA-2, so their temperature and wind are not independent of each other.
- Heights differ: NASA wind is at 2 m; the others are not documented here.

## Download again (internet)

```powershell
.venv\Scripts\python scripts\verify_data_sources.py
.venv\Scripts\python scripts\download_ground_sensors.py downloads\ground
.venv\Scripts\python scripts\download_nasa_data.py downloads\nasa
```

The first command fetches 15 and 16 June 2019 from NASA and compares them with the archive. On 26 December 2026 all 48 values were identical. NSRDB files are over a terabyte a year, so `scripts/build_holdout_2023.py` reads only the needed cell; it needs `backend/requirements-prep.txt`. Downloads never replace the verified package.

The 2023 supplement was built this way because the supplied package ends in 2022: meter and sensor values come from the original files in the package, satellite values were fetched from the addresses above.

The Bengaluru plant is computer generated (`scripts/make_synthetic.py`), labelled synthetic everywhere and never used in research results.
