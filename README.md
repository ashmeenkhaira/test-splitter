# pytest-timesplit

[![tests](https://github.com/ashmeenkhaira/test-splitter/actions/workflows/tests.yml/badge.svg)](https://github.com/ashmeenkhaira/test-splitter/actions/workflows/tests.yml)
[![python](https://img.shields.io/badge/python-3.11-blue)](https://www.python.org/)
[![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**Split your pytest suite across parallel CI machines by how long each test
actually takes, so every machine finishes at about the same time.**

On a fork of Airbyte's Python CDK (4,677 tests, 4 machines), the slowest machine
finished in **288s instead of 392s** with an even split by test count:
**26% faster** at the same CI cost (median of 3 runs).

<!-- TODO: record a terminal cast and drop it in here, e.g.
     vhs demo.tape   (or: termtosvg docs/demo.svg)
     ![demo](docs/demo.svg)
-->

## Quickstart

```bash
pip install git+https://github.com/ashmeenkhaira/test-splitter

pytest                              # 1. record timings -> .test-durations.json (commit it)
pytest --shard 1 --num-shards 4     # 2. on each machine, run just that shard
pytest-timesplit-merge              # 3. fold shard timings back into the master file
```

pytest finds the plugin automatically once it is installed. That is the whole
tool: three commands. [Full usage](#usage) · [GitHub Actions example](#github-actions)

## Will this help my repo?

Time-based splitting only pays off when **a few tests dominate the total
runtime**. If your slowest test is less than roughly 10% of total runtime,
per-machine setup cost will swallow the gain, and splitting by count is good
enough.

Record timings once (`pytest`), then check your own suite:

```bash
python -c "import json;d=sorted(json.load(open('.test-durations.json')).values(),reverse=True);print(f'slowest test = {d[0]/sum(d):.1%} of total runtime ({len(d)} tests, {sum(d):.0f}s)')"
```

```
slowest test = 25.3% of total runtime (4677 tests, 690s)
```

Above ~10%, read on. Below it, this plugin probably is not worth installing —
[here are the three repos I measured](#when-it-doesnt-help), including the two
where it did not help.

## Why

When tests are split across machines, the CI job is only as fast as the slowest
machine. Splitting by test count ignores that one test can take minutes while
thousands take milliseconds, so whichever machine gets the slow tests holds
everyone up. pytest-timesplit records each test's duration and uses it to balance
the machines.

## How it works

Every machine collects the full list of tests, splits it the same way, and keeps
only its own part. The machines never need to talk to each other, and every test
runs exactly once.

```mermaid
flowchart LR
    A["pytest<br/>full suite, once"] --> M[".test-durations.json<br/>committed"]
    M --> S1["machine 1<br/>--shard 1"]
    M --> S2["machine 2<br/>--shard 2"]
    M --> S3["machine 3<br/>--shard 3"]
    M --> S4["machine 4<br/>--shard 4"]
    S1 --> D["4 x<br/>.test-durations.shardN.json"]
    S2 --> D
    S3 --> D
    S4 --> D
    D --> G["pytest-timesplit-merge"]
    G -->|"timings stay fresh"| M
```

The split is greedy, longest test first: sort the tests by recorded time, then
give each one to the machine with the least total time so far. Five tests on two
machines:

| tests: 8s, 5s, 4s, 3s, 2s | machine A | machine B | slowest |
|---|---|---|---|
| split by count, in order | 8 + 4 + 2 = 14s | 5 + 3 = 8s | 14s |
| timesplit, longest first | 8 + 3 = 11s | 5 + 4 + 2 = 11s | **11s** |

A test with no recorded time (a new test, or no timings file at all) counts as
1 second. With no timings file, this becomes an even split by count.

## Usage

**1. Record timings.** Run the whole suite once, without `--shard`:

```bash
pytest
```

This writes `.test-durations.json` to your project root (pytest's rootdir): each
test's ID and its duration in seconds (setup + call + teardown). Commit this file.

**2. Run one shard.** On each machine, say which shard it is and how many there are:

```bash
pytest --shard 1 --num-shards 4
```

Each shard also saves its own timings to `.test-durations.shard<N>.json`. Add
`.test-durations.shard*.json` to your `.gitignore`.

**3. Keep the timings fresh.** Recorded times go stale as the code changes: new
tests fall back to the 1 second default, and tests that got slower or faster keep
their old numbers until someone re-records the whole suite by hand. Instead, merge
what the shards already measured:

```bash
pytest-timesplit-merge          # or: python -m pytest_timesplit.merge
```

This reads every `.test-durations.shard*.json` in the current directory and folds
them into `.test-durations.json`. Tests that ran get their new time, tests that
didn't keep the time they had, and a test reported by two shards is flagged — it
should be impossible, so it means the split is broken.

**One rough edge:** nothing prunes entries for tests that were deleted or renamed,
so the file grows slowly. Stale entries are harmless — they never match a
collected test — but they are not cleaned up.

### GitHub Actions

<details>
<summary><b>Copy-paste workflow</b> — matrix job, artifact upload, and the merge job</summary>

```yaml
jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false          # let every shard finish even if one fails
      matrix:
        shard: [1, 2, 3, 4]
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with:
          python-version: "3.13"
      - run: pip install -r requirements.txt    # your project's dependencies
      - run: pip install git+https://github.com/ashmeenkhaira/test-splitter
      - run: pytest --shard ${{ matrix.shard }} --num-shards 4

      - uses: actions/upload-artifact@v7
        if: always()
        with:
          name: durations-${{ matrix.shard }}
          path: .test-durations.shard${{ matrix.shard }}.json
          include-hidden-files: true     # the file name starts with "."

  merge-timings:
    needs: test                           # waits for every shard to finish
    if: github.ref == 'refs/heads/main'   # see the note below
    runs-on: ubuntu-latest
    permissions:
      contents: write                     # to push the updated file
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with:
          python-version: "3.13"
      - run: pip install git+https://github.com/ashmeenkhaira/test-splitter
      - uses: actions/download-artifact@v7
        with:
          pattern: durations-*
          merge-multiple: true            # all shard files into one folder
      - run: pytest-timesplit-merge
      - run: |
          git config user.name github-actions
          git config user.email github-actions@github.com
          git add .test-durations.json
          git diff --staged --quiet || git commit -m "Update test durations"
          git push
```

**Why main-branch-only.** This job pushes a commit, so it needs write access. Run
it on pull requests and a PR from a fork could influence what gets committed using
your repository's own credentials. Restricting it to your default branch also
avoids concurrent pull requests fighting over the same generated file.

</details>

## Benchmark: Airbyte Python CDK

| slowest machine | run 1 | run 2 | run 3 | **median** |
|---|---|---|---|---|
| 1 machine | 690s | 901s | 696s | **696s** |
| split by count, 4 machines | 436s | 365s | 392s | **392s** |
| timesplit, 4 machines | 271s | 288s | 297s | **288s** |

**26% faster** than splitting by count (21–38% across runs, faster in all 3), and
**2.4× faster** than one machine, at the same cost as splitting by count.

<details>
<summary><b>Full setup, cost, and why it is not 4× faster</b></summary>

**Setup.** A [fork](https://github.com/ashmeenkhaira/airbyte-python-cdk/tree/timesplit-bench)
of [airbytehq/airbyte-python-cdk](https://github.com/airbytehq/airbyte-python-cdk),
running Airbyte's own CI test command
(`poetry run coverage run -m pytest -m "not linting and not super_slow and not flaky"`):
4,677 tests on GitHub-hosted `ubuntu-latest` machines. Each run starts three
setups at the same time:

- **1 machine**: the whole suite
- **split by count**: 4 machines, no timings file, so the tests are spread evenly by count
- **timesplit**: 4 machines, using timings recorded in an earlier full run

Each number is the slowest machine's time, from its first log line to pytest's
final summary. It includes checkout and installing dependencies, but not time
spent waiting for GitHub to assign a machine.

- **Same cost as splitting by count:** 17 / 19 / 18 billed minutes vs 19 / 19 / 18.
  Four machines do cost more than one (12 / 16 / 12), because each machine repeats
  checkout and install.
- **Why not 4× faster?** One test, `test_jsonl_decoder_memory_usage`, takes
  124–231s on its own. No split can finish before its longest test, and
  timesplit's slowest machine was that test plus about 30s of others.
- Workflow: [`bench.yml`](https://github.com/ashmeenkhaira/airbyte-python-cdk/blob/timesplit-bench/.github/workflows/bench.yml)
  · [all runs](https://github.com/ashmeenkhaira/airbyte-python-cdk/actions/workflows/bench.yml)

**Side finding.** Splitting exposed 3 order-dependent tests in the CDK. They pass
when the whole suite runs in order and fail when it is split, the same way in every run:

- `test_source_declarative_w_custom_components.py::test_register_components_from_file_is_gated`
- `test_default_file_based_stream.py::TestFileBasedErrorCollector::test_yield_and_raise_collected`
- `test_default_file_based_stream.py::TestFileBasedErrorCollector::test_collect_parsing_error[Multiple errors]`

The slowest machine in each run passed cleanly, so the times above are unaffected.

</details>

## When it doesn't help

Three repos, measured:

| repo | tests | total | slowest test, as a share of total | result |
|---|---|---|---|---|
| Airbyte Python CDK | 4,677 | ~690s | 160–230s — **~25%** | **26% faster** |
| [networkx](https://github.com/networkx/networkx) | 10,882 | 239s | 65s — 27%, but unstable | slower: 110s vs 93s |
| [Reflex](https://github.com/reflex-dev/reflex) | 12,986 | 234s | 5.2s — **2.2%** | ~7%, inside CI noise |

<details>
<summary><b>Why the other two did not pay off</b></summary>

**networkx** had the skew but not the stability: its slowest test took 65s in a
full run and about 19s alone in a shard, so the recorded time misled the split.
91% of its tests run in under 10 ms.

**Reflex** was flat to begin with — 89% of its tests run in under 10 ms and no
single test exceeds 2.2% of the suite, so an even split by count was already
near-optimal. The simulated gain at 4 machines was 16%, but each machine pays
~85s of checkout and dependency install, which cuts the real gain to about 7% —
smaller than the ±20% run-to-run variance of GitHub's own machines. Notably the
split itself was *optimal*: it matched the theoretical lower bound at every shard
count. The workload was the limit, not the algorithm.

</details>

## Status and limitations

- Not on PyPI yet; install from GitHub.
- Entries for deleted or renamed tests are never pruned from the timings file.
- New measurements replace old ones outright. CI timings are noisy — the same
  test varied 124–231s across identical runs in the benchmark above — so a
  smoothed or averaged merge would likely be more stable than a plain overwrite.
- Not tested together with pytest-xdist: each worker would write the same
  timings file.

## Related

[pytest-split](https://github.com/jerry-git/pytest-split) (first released
February 2020) is a mature plugin that splits by recorded duration too, using the
same greedy longest-first approach — an algorithm that goes back to
[Graham, 1969](https://en.wikipedia.org/wiki/Multiprocessor_scheduling), so
neither project invented it. This one is a from-scratch implementation, written to
learn pytest's plugin hooks and to measure the effect on real codebases.

The one place the designs differ is keeping the timings fresh. pytest-split reads
a durations file that someone has to regenerate by hand, so it drifts out of date
as the codebase changes. Here, each shard writes its own
`.test-durations.shard<N>.json` and `pytest-timesplit-merge` folds them back into
the master file, so the runs you already pay for keep the timings current.

<details>
<summary>That design is not original either</summary>

A pytest-split user proposed exactly it in
[issue #20](https://github.com/jerry-git/pytest-split/issues/20) in June 2021 —
*"store the group durations as artifacts, and then have an additional job in the
workflow which depends on the group runs that consolidates all the separate
artifacts into one duration file"* — after noticing that sharing one cached file
between concurrent shard jobs races. The issue is still open and unanswered, so
this is an implementation of someone else's idea, not a new one.

</details>
