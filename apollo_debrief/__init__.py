"""APOLLO 2028 session debrief.

The pipeline steps, in the order pipeline.py runs them (each step uses only the results of earlier ones):

    1. loading/   export JSON       -> LoadedSession    (what is in the export)
    2. features/  LoadedSession     -> SessionFeatures  (timing and mix of each team's actions)
    3. rules/     SessionFeatures   -> SessionFacts     (what may be said, with evidence)
    4. report/    SessionFacts      -> Report           (what is said, in sentences) -> Markdown
    5. llm/       Report            -> RephrasedReport  (the same, phrased by the local LLM; only if one is set)
    6. validation/  Report          -> issues           (does the text match the facts? also used by llm/)
    7. store/     Report, Markdown  -> output/          (the saved report, how it was made and the evidence of each line)

main.py checks the Python version and starts cli.py (arguments, printing, saving), which calls pipeline.py.
Step 7 and the Markdown text are run by cli.py, because pipeline.py saves nothing.

Shared by the steps: models.py (the data passed between them), issues.py (data problems),
config_models.py and settings.py (the files in config/), phases.py (the days of each phase),
rounding.py and english_text.py (small helpers), render.py (the text printed on the terminal), terminal.py (when to use colours).
"""

# Saved with every report. MAJOR.MINOR.PATCH: raise MINOR when the reports or their .json change (e.g. a new
# kind of fact), PATCH for a fix or a change that cannot be seen in them. Changes in config/ need no new version
# (config_hash shows them), and the prompts have their own (llm/prompt.py).
__version__ = "0.3.0"
