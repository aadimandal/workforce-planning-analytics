# Integrated practicum website

## Preview locally

From this checkout with Python 3.12 in an active virtual environment:

```bash
python -m pip install -r requirements-docs.txt
python scripts/build_website.py
python -m http.server 8766 --bind 127.0.0.1 --directory site-integrated
```

Open <http://127.0.0.1:8766/> for the landing page or <http://127.0.0.1:8766/docs/> for the technical write-up. The landing page assets are in `website/`. All 21 original documentation pages render from `docs/`. To preview only the documentation, use `python -m mkdocs serve`. For the independent synthetic workflow, see [Reproduce the synthetic demonstration](docs/reproduce.md).

## Template and fonts

Omkar Kulkarni authored the original [Staffing Planner website](https://github.com/omkar-kulkarni-purdue/staffing-planner). The HTML, CSS, calculator JavaScript and favicon are adapted from commit `42731a368b8480a58db1aa80f2d4817ddd725107` for private faculty review with his authorization confirmed by the team. Publication, redistribution and broader licensing are separate decisions.

Inter and JetBrains Mono are bundled with their respective SIL Open Font Licenses. [Inter license](docs/assets/fonts/inter-OFL.txt) · [JetBrains Mono license](docs/assets/fonts/jetbrains-mono-OFL.txt)
