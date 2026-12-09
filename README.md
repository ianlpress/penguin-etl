# Penguin ETL

This pipeline takes the Palmer Penguins dataset, cleans it, and saves the penguin's average body mass (in kg) for each species on each island. It all runs in one Docker container, so the only thing you have to install is Docker.

## Architecture

![Architecture diagram](assets/architecture.svg)

The sample data is copied into the image when it's built. The container writes its results to `/app/output`, which is mounted from the `output/` folder on the host, so the files are still there after the container exits. If MongoDB Atlas credentials are passed in at run time, the summary also gets loaded into Atlas.

## Data

[Palmer Penguins](https://allisonhorst.github.io/palmerpenguins/) ([CSV](https://raw.githubusercontent.com/allisonhorst/palmerpenguins/main/inst/extdata/penguins.csv)): 344 penguins with species, island, body measurements, sex, and year. Missing values are written as `NA`. A fixed copy is saved in `data/penguins.csv`.

## What the pipeline does - ETL!

- **Extract:** reads the CSV and checks that all 8 expected columns are there
- **Transform:**
  - converts the measurement columns to numbers (bad values like `abc` become missing)
  - strips extra spaces, lowercases `sex`, and fills in a missing sex as `unknown`
  - drops duplicate rows
  - rejects rows with a missing or invalid body mass, and saves them with a reason
  - adds `body_mass_kg` (grams / 1000)
  - counts penguins and averages their mass by species and island
- **Load:** writes the summary, the rejected rows, and the run metrics to `output/`, and optionally to MongoDB Atlas

## Build - run - test

Build the image:

```bash
docker build -t penguin-etl:0.1.0 .
```

Run the whole pipeline on the sample data:

```bash
docker run --rm -v "$(pwd)/output:/app/output" penguin-etl:0.1.0
```

Run the tests inside the container (exits with status 1 if any test fails):

```bash
docker run --rm --entrypoint pytest penguin-etl:0.1.0 -v
```

The tests in `tests/` use a small 7-row sample (`tests/sample_penguins.csv`) and cover extraction, the transformations, missing/invalid data, loading, and the full pipeline.

### Running it without building

The image is on the GitHub Container Registry, so this works without cloning or building anything:

```bash
docker run --rm -v "$(pwd)/output:/app/output" ghcr.io/ianlpress/penguin-etl:0.1.0
```

## Output

After a run, `output/` has:

- `penguin_summary.csv`: the summary
- `rejected_rows.csv`: the rows that got dropped and why
- `run_metrics.json`: counts and how long the run took

Expected summary for the sample data (also saved in [`expected/penguin_summary.csv`](expected/penguin_summary.csv)):

| species | island | penguins | avg_body_mass_kg |
|---|---|---|---|
| Adelie | Biscoe | 44 | 3.71 |
| Adelie | Dream | 56 | 3.69 |
| Adelie | Torgersen | 51 | 3.71 |
| Chinstrap | Dream | 68 | 3.73 |
| Gentoo | Biscoe | 123 | 5.08 |

The metrics it prints for that run:

```text
  records_read             344
  duplicates_removed       0
  records_rejected         2
  records_kept             342
  summary_rows_written     5
  mongo_documents_written  None
  elapsed_seconds          0.009
```

The 2 rejected rows are the two penguins with no measurements.

## Configuration (optional): MongoDB Atlas

The CSV output doesn't need any setup. To also load the summary into Atlas, copy `.env.example` to `.env`, fill in your cluster URL, user, and password, and run:

```bash
docker run --rm --env-file .env -v "$(pwd)/output:/app/output" penguin-etl:0.1.0
```

| Variable | Default |
|---|---|
| `MONGODB_ATLAS_URL` | none (if it isn't set, the Atlas load is skipped) |
| `MONGODB_ATLAS_USER` | none |
| `MONGODB_ATLAS_PWD` | none |
| `MONGODB_DATABASE` | `penguins` |
| `MONGODB_COLLECTION` | `summary` |

Each run replaces what's in the collection, so running it twice doesn't double the documents. `.env` is ignored by git and Docker, so the password never ends up in the repo or the image.

## Cloud run (EC2)

I ran the image from `ghcr.io` on an EC2 instance in the AWS Learner Lab. The steps are in [`docs/ec2.md`](docs/ec2.md), and the evidence is in `results/`:

- [`results/ec2-run.txt`](results/ec2-run.txt): the instance info and the pipeline's output
- [`results/ec2-penguin_summary.csv`](results/ec2-penguin_summary.csv): the summary file saved on the instance

## Credits

- **Data:** Horst AM, Hill AP, Gorman KB (2020). palmerpenguins. doi:10.5281/zenodo.3960218. Collected by Dr. Kristen Gorman and the Palmer Station LTER. CC0.
- **Code:** pandas, PyMongo, pytest, and uv. Also, the Dockerfile is based on my DS 2022 Lab 09 assignment.
- **AI use:** I used Claude Code to help me when I confronted issues in this project.

## License

[MIT](LICENSE)
