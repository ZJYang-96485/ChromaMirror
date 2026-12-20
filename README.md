# ChromaMirror
An AI-powered smart mirror integrating deep learning, computer vision, color science, and automated fabric selection for personalized color analysis. Developed for UIUC Engineering Open House 2027.

## CP04.1 · Interactive Color Engineering Lab

Run `./cp041` for the browser exhibit or open [ChromaMirror.html](ChromaMirror.html)
directly from disk. Try **Dim**, **Use gray card**, then **Overexpose** with
Coral. One simulation runs a small neural network locally. A separate activity
explores earlier validation results. The page uses no camera or visitor storage.

[Launch and rehearsal guide](docs/CP04_1.md) · [Experience review](output/pdf/CP04_1-Experience-Review.pdf) · [Performance data](docs/cp04_1-performance.json)

For the one-fabric physical rehearsal, use [the manual two-window controls](docs/CP04.md)
with `./cp04 booth`. For the earlier side-by-side guided visit, use `./cp03 compare`.
The older checkpoint reports describe the software as it was at each milestone.

## CP03 · Fabric table

Run `./cp03 compare` with Python 3.11 or 3.12 and Tk. Select the fabrics on hand
in Setup. Use `./cp03 cards` to prepare the printable takeaways. The exhibit works
offline without research packages, model weights or a camera.

[Table and private pilot instructions](docs/CP03.md) · [Printable sample sheet](docs/cp03-cards.html) · [Validation results](docs/cp03-metrics.json)

The table is ready for three timed rehearsals. Camera work remains private and
operator-initiated. Neither framing method reached the repeatability target in
every mild lighting and framing test.

## CP01 · Two-season shortlist

CP01 measures how often a model ranks the assigned season first or second. It covers
local research on published feature tables and masked portraits. It does not measure
personal preference, fabric suitability or performance at the exhibition.

[Read the results and limitations](docs/CP01.md) · [Source inventory](docs/inventory.json) · [Metrics](docs/metrics.json)

### Run from the repository root

Use Python 3.11 or 3.12. The recorded environment was Python 3.11.3 on Apple
silicon. The first run downloads several thousand files. Anonymous Hugging Face
access can take multiple rate windows. The client waits for the provider's reset
and checks all files before accepting a snapshot. No paid services are needed.

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements-vision.txt
./cp01 all
```

For the feature branch alone, install `requirements.txt` instead and run
`./cp01 all --only features`. [Resolved packages](requirements-lock.txt) record
the tested macOS environment. For a matching platform, use that file in place of
`requirements-vision.txt` to pin transitive versions. The current setup uses
CUDA, then MPS, then CPU in availability order. No remote tracking is used.

### Individual stages

| Task | Command |
| --- | --- |
| Download and validate sources | `./cp01 acquire` |
| Audit and write both splits | `./cp01 audit --offline` |
| Fit the reference and strict feature models | `./cp01 features --offline` |
| Fit the image model | `./cp01 images --offline` |
| Evaluate frozen models | `./cp01 evaluate --offline` |
| Reload in fresh Python processes and time CPU inference | `./cp01 verify --offline` |
| Generate aggregate JSON and SVGs | `./cp01 report --offline` |
| Rerun from validated local data and checkpoints | `./cp01 all --offline` |
| Test with synthetic inputs | `PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v` |

Add `--only features` or `--only images` to acquisition, audit, evaluation,
verification or the full run to isolate that branch. Run audit before training.
The full command runs acquisition in parallel and continues available branches
when a source fails. Retry the same command to resume. An incomplete training
branch returns a nonzero exit after remaining work. Gated auxiliary datasets
are recorded separately in the inventory.

Settings live in [configs/cp01.toml](configs/cp01.toml). Each family uses the same
published test partition across its models. The checkpoint cache checks the
configuration, split digest and artifact hashes. Set a fresh `run` directory
for a new experiment or after changing model code. The image trainer saves a
resumable state after each epoch.

| Local path | Contents |
| --- | --- |
| `data/` | Verified downloads, pinned snapshot index and private file hashes |
| `runs/cp01/summary.json` | Most recent command, device and stage outcomes |
| `runs/cp01/*_audit.json`, `*_train.json`, `*_eval.json`, `*_verify.json` | Detailed per-branch records |
| `runs/cp01/models/` | Weights, schemas, preprocessing and separate probe arrays |
| `runs/cp01/report/` | Regenerated aggregate figures, inventory and metrics |

Keep data, row assignments, logs, cached arrays and checkpoints local. Only reviewed
aggregate exports belong in `docs/`. No exhibition, camera capture or public
deployment is authorized by this checkpoint. See the [access notes](docs/CP01.md#sources-and-access)
before using the sources.

## CP02 · Camera readiness

**Start with the camera-free comparison.** Both frozen pipelines missed
the repeatability target. [Read CP02](docs/CP02.md) for the measured results,
[aggregate metrics](docs/cp02-metrics.json) and [operator checklist](output/pdf/CP02-checklist.pdf).

Use the CP01 environment and run the following from this checkout. The
swatch screen needs Tk and a local display. It opens without camera access
and requires no research weights, datasets or MediaPipe assets.

```sh
./cp02 compare
```

For research replay, keep the original CP01 run and data in place.
Install the additional requirements, cache the two pinned Google models
once, then run the offline experiment and render the aggregate report.

```sh
.venv/bin/python -m pip install -r requirements-cp02.txt
./cp02 setup
./cp02 replay
./cp02 report
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
```

Only `setup` downloads assets. `replay --only verify`, `replay --only masked`
and `replay --only raw` isolate stages. Run `report` after a full replay.
Results stay under `runs/cp02/`. To recover missing CP01 inputs in a fresh
checkout, see the CP01 setup above. A new fit is a separate experiment.
The historical checks expect the original selections and splits.

A **consenting adult teammate** can start the supervised engineering test
with `./cp02 camera --adult-consent --path images` or replace `images` with
`features`. Use a neutral drape, a matte 18% gray card and stable neutral
lighting. The camera starts only on the preview button. The display also
offers the camera-free route. Do not use the research weights with the public.
