# leetcode-scheduler

[![License: CC BY-NC 4.0](https://img.shields.io/badge/License-CC%20BY--NC%204.0-lightgrey.svg)](https://creativecommons.org/licenses/by-nc/4.0/)

LeetCode spaced-repetition scheduler — review the right problems at the right time.

## What it does

Tracks your LeetCode/NeetCode practice and schedules reviews using a spaced repetition algorithm (SM-2-ish). Problems you find hard come back sooner; ones you nail are pushed further out (capped at 90 days, growing at most 30 days per step).

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

## Importing problems

Format your problems in a markdown file like this:

```markdown
### Topic Name

| Name | Date | Confidence |
|------|------|------------|
| [Problem Title](https://leetcode.com/problems/...) | 01 Jan | 2 |
```

- **Date**: `DD Mon` (e.g. `14 May`)
- **Confidence**: `1` (hard), `2` (ok), `3` (easy)

Then use the **Import** button in the sidebar to load it.

## Grading

When marking a task done, grade yourself:

| Grade | Meaning |
|-------|---------|
| 1 | Hard — forgot or needed hints |
| 2 | OK — solved with some effort |
| 3 | Easy — solved cleanly |

The next review interval adjusts automatically based on your grade.

## Data

Tasks are stored locally in `tasks.json`. The file is auto-created on first import.
