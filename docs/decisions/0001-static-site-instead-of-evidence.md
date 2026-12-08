# 0001: A Python-rendered static site instead of Evidence

**Context.** The plan used Evidence (SQL and Markdown BI on DuckDB) for the report. When the build started, the Evidence setup path we checked pointed to a hosted product whose CLI installs through a piped shell script and needs an account login. This project's rules forbid both, and a portfolio site should build from the repository alone.

**Decision.** Render the site with Jinja2 and inline SVG from `artefacts/summary.json`, with a small script that only looks results up in a precomputed grid. No Node toolchain.

**Consequences.** Charts are hand-built (line, heatmap, bars), each with a table view. Interactive filtering is limited to what can be precomputed. The Pages job renders the committed run and never reruns the pipeline, so the live site matches the README.
