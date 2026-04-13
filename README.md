# paper_reader

`paper_reader` is the Phase 0 scaffold for a paper reading CLI project.

## Requirements

- Conda
- Python 3.11

## Create the environment

```bash
conda env create -f environment.yml
conda activate paper_reader
```

## Configure local environment variables

Copy `.env.example` to `.env`, then fill in your values:

```env
DEEPSEEK_API_KEY=your_api_key_here
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEFAULT_MODEL=deepseek-chat
```

## Install and run

After the conda environment is created, the project is installed in editable mode by `environment.yml`.

Useful commands:

```bash
paper-reader --help
paper-reader config
python -m paper_reader config
```

The `config` command only reports the active configuration. It does not make any network requests.
