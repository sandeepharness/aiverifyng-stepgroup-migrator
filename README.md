# AIVerifyNG → Containerised Step Group Migrator

In Verify NG, the `AIVerifyNG` step now runs inside a **container step group**.
The data-collection infrastructure that used to live inside the step `spec`
(`spec.dataCollectionInfrastructure`) must move up to the wrapping step group's
`stepGroupInfra`. Pipelines authored in the old format are therefore broken and
need to be rewritten.

This tool rewrites any old-format `AIVerifyNG` step into the new containerised
step-group form automatically, preserving YAML key order, quoting and comments.

## What it changes

For every `AIVerifyNG` step it finds (anywhere — `steps`, `parallel`,
`rollbackSteps`, nested step groups), it:

- Wraps the step in a `stepGroup` with `identifier: <id>_Group`.
- Moves `spec.dataCollectionInfrastructure.spec.{connectorRef, namespace, ...}`
  up to `stepGroup.stepGroupInfra.spec`.
- Moves the infra's `resources` down to the step's `spec.resources`.
- Converts `spec.healthSourceRefs` (list of strings) into `spec.healthSources`
  (list of `{ healthSourceRef: <value> }`).
- Preserves everything else (`name`, `timeout`, `sensitivity`,
  `failOnNoAnalysis`, `failureStrategies`, `when`, ...).

See [`examples/example-before.yaml`](examples/example-before.yaml) and
[`examples/example-after.yaml`](examples/example-after.yaml).

## Install

```bash
pip install -r requirements.txt
```

## Usage

```bash
# In-place edit (creates a .bak backup)
python3 aiverifyng-to-stepgroup.py pipeline.yaml

# Preview only, no writes
python3 aiverifyng-to-stepgroup.py pipeline.yaml --dry-run

# Write to a separate file
python3 aiverifyng-to-stepgroup.py pipeline.yaml -o pipeline.fixed.yaml

# Pipe through stdin/stdout
cat pipeline.yaml | python3 aiverifyng-to-stepgroup.py -

# Bulk-migrate every YAML under a directory (e.g. a .harness folder)
python3 aiverifyng-to-stepgroup.py --dir .harness
```

## Notes

- The step group is given a distinct identifier (`<id>_Group`) to avoid a
  duplicate-identifier error with the inner step.
- Run it once on old-format files. A step that no longer has
  `dataCollectionInfrastructure`/`healthSourceRefs` is left untouched.
- If your Verify NG instance rejects the extra `spec` fields (`sensitivity`,
  `failOnNoAnalysis`, `timeout`), remove them from the step `spec`.
