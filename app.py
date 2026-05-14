import json
import os
import re
from dataclasses import dataclass, asdict
from datetime import date, datetime, timedelta
from typing import List, Dict, Optional

import pandas as pd
import streamlit as st


# ----------------------------
# Config
# ----------------------------
DATA_PATH = "tasks.json"
DEFAULT_MD_PATH = "tasks.md"

LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
ROW_RE = re.compile(r"^\|\s*(.*?)\s*\|\s*(\d{2}\s+[A-Za-z]{3})\s*\|\s*([123])\s*\|\s*$")
TOPIC_RE = re.compile(r"^\s*###\s+(.+?)\s*$")


# ----------------------------
# Spaced repetition model (simple SM-2-ish)
# grade: 1 (hard), 2 (ok), 3 (easy)
# interval grows beyond 3 days after multiple passes
# ----------------------------
@dataclass
class Task:
    id: str
    topic: str
    title: str
    url: str
    last_done: str  # ISO date: YYYY-MM-DD

    # review grade (1..3) used when you mark "Done today"
    confidence: int  # 1..3

    # spaced repetition state
    interval: int = 2        # days until next review
    reps: int = 0            # consecutive successful reviews (grade >= 2)
    ease: float = 2.5        # growth factor; keep >= 1.3

    @property
    def last_done_date(self) -> date:
        return datetime.strptime(self.last_done, "%Y-%m-%d").date()

    def due_date(self) -> date:
        return self.last_done_date + timedelta(days=int(self.interval))


def schedule_next(task: Task, grade: int) -> None:
    """Update task.interval/reps/ease based on today's grade."""
    grade = int(grade)

    # hard -> reset and shorten
    if grade <= 1:
        task.reps = 0
        task.ease = max(1.3, task.ease - 0.20)
        task.interval = 1
        return

    # ok/easy -> grow
    task.reps += 1

    if grade == 2:
        task.ease = max(1.3, task.ease - 0.05)
        if task.reps == 1:
            task.interval = 2
        elif task.reps == 2:
            task.interval = 4
        else:
            new_interval = int(round(task.interval * task.ease))
            task.interval = min(new_interval, task.interval + 30)
    else:  # grade == 3
        task.ease = task.ease + 0.10
        if task.reps == 1:
            task.interval = 3
        elif task.reps == 2:
            task.interval = 7
        else:
            new_interval = int(round(task.interval * task.ease))
            task.interval = min(new_interval, task.interval + 30)

    # safety caps
    task.interval = max(1, min(task.interval, 90))


# ----------------------------
# Helpers
# ----------------------------
def _safe_id(topic: str, title: str, url: str) -> str:
    base = f"{topic}::{title}::{url}".lower()
    return re.sub(r"[^a-z0-9]+", "-", base).strip("-")


def parse_day_month_no_year(s: str, today: date) -> date:
    # Parses "01 Feb" as current year, with a small rollover adjustment.
    d = datetime.strptime(s.strip(), "%d %b").date().replace(year=today.year)
    # If it looks far in the future relative to today, assume it was last year (year rollover).
    if d > today + timedelta(days=30):
        d = d.replace(year=today.year - 1)
    return d


def parse_markdown(md_text: str, today: date) -> List[Task]:
    tasks: List[Task] = []
    topic: Optional[str] = None

    for line in md_text.splitlines():
        m_topic = TOPIC_RE.match(line)
        if m_topic:
            topic = m_topic.group(1).strip()
            continue

        m_row = ROW_RE.match(line)
        if not m_row or not topic:
            continue

        name_cell, date_cell, conf_cell = m_row.groups()

        m_link = LINK_RE.search(name_cell)
        if not m_link:
            continue

        title, url = m_link.group(1).strip(), m_link.group(2).strip()
        last_done_dt = parse_day_month_no_year(date_cell, today)
        conf = int(conf_cell)

        # Initialize spaced repetition state from old rule: interval ~= confidence days
        task = Task(
            id=_safe_id(topic, title, url),
            topic=topic,
            title=title,
            url=url,
            last_done=last_done_dt.isoformat(),
            confidence=conf,
            interval=conf,
            reps=0,
            ease=2.5,
        )
        tasks.append(task)

    return tasks


def load_tasks() -> Dict[str, Task]:
    if not os.path.exists(DATA_PATH):
        return {}
    with open(DATA_PATH, "r", encoding="utf-8") as f:
        raw = json.load(f)

    out: Dict[str, Task] = {}
    for t in raw:
        # backward compatible defaults
        conf = int(t.get("confidence", 2))
        out[t["id"]] = Task(
            id=t["id"],
            topic=t["topic"],
            title=t["title"],
            url=t["url"],
            last_done=t["last_done"],
            confidence=conf,
            interval=int(t.get("interval", conf)),  # if missing, mimic old behavior
            reps=int(t.get("reps", 0)),
            ease=float(t.get("ease", 2.5)),
        )
    return out


def save_tasks(tasks_by_id: Dict[str, Task]) -> None:
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump([asdict(t) for t in tasks_by_id.values()], f, ensure_ascii=False, indent=2)


def upsert_tasks(tasks_by_id: Dict[str, Task], new_tasks: List[Task]) -> Dict[str, Task]:
    for t in new_tasks:
        if t.id not in tasks_by_id:
            tasks_by_id[t.id] = t
    return tasks_by_id


def status_for(due: date, today: date) -> str:
    if due < today:
        return "Overdue"
    if due == today:
        return "Due today"
    return "Upcoming"


# ----------------------------
# UI
# ----------------------------
st.set_page_config(page_title="LeetCode Review Scheduler", layout="wide")
today = date.today()

st.title("LeetCode Review Scheduler")
st.caption(
    f"Today: **{today.isoformat()}** • Rule: **due = last_done + interval(days)** • "
    f"Grade when reviewing: **1=🤕, 2=😐, 3=😎**"
)

tasks_by_id = load_tasks()

with st.sidebar:
    st.header("Import")

    uploaded = st.file_uploader("Markdown file", type=["md", "markdown"])
    import_clicked = st.button("Import Markdown", use_container_width=True)

    md_text = None
    if import_clicked:
        if uploaded is not None:
            md_text = uploaded.read().decode("utf-8", errors="replace")
        elif os.path.exists(DEFAULT_MD_PATH):
            with open(DEFAULT_MD_PATH, "r", encoding="utf-8") as f:
                md_text = f.read()
        else:
            st.warning("No file uploaded and tasks.md not found.")

    if md_text:
        parsed = parse_markdown(md_text, today)
        before = len(tasks_by_id)
        tasks_by_id = upsert_tasks(tasks_by_id, parsed)
        save_tasks(tasks_by_id)
        st.success(f"Imported {len(parsed)} rows. Total tasks: {len(tasks_by_id)} (was {before}).")

    st.divider()
    st.header("Filters")

    ALL = "All"
    all_topics = sorted({t.topic for t in tasks_by_id.values()})
    selected_topics = st.multiselect("Topics", options=[ALL] + all_topics, default=[ALL])

    status_options = [ALL, "Overdue", "Due today", "Upcoming"]
    selected_status = st.multiselect("Status", options=status_options, default=[ALL])

    conf_min, conf_max = st.slider("Grade range", 1, 3, (1, 3))

    st.divider()
    st.header("Add task")

    existing_topics = sorted({t.topic for t in tasks_by_id.values()})
    NEW_TOPIC = "(new topic)"
    topic_pick = st.selectbox("Topic", options=[NEW_TOPIC] + existing_topics if existing_topics else [NEW_TOPIC])

    topic_custom = ""
    if topic_pick == NEW_TOPIC:
        topic_custom = st.text_input("New topic", placeholder="e.g. Sliding Window")
        final_topic = topic_custom.strip()
    else:
        final_topic = topic_pick.strip()

    with st.form("add_task_form", clear_on_submit=True):
        title_in = st.text_input("Title", placeholder="e.g. Maximum Average Subarray I")
        url_in = st.text_input("URL", placeholder="https://leetcode.com/problems/...")
        conf_in = st.selectbox("Default grade (used when you mark done)", [1, 2, 3], index=1)
        add = st.form_submit_button("Add", use_container_width=True)

        if add:
            if not final_topic:
                st.error("Pick an existing topic or type a new one.")
            elif not (title_in and url_in):
                st.error("Title and URL are required.")
            else:
                conf = int(conf_in)
                t = Task(
                    id=_safe_id(final_topic, title_in.strip(), url_in.strip()),
                    topic=final_topic,
                    title=title_in.strip(),
                    url=url_in.strip(),
                    last_done=today.isoformat(),
                    confidence=conf,
                    interval=conf,  # start with 1/2/3 days
                    reps=0,
                    ease=2.5,
                )
                tasks_by_id[t.id] = t
                save_tasks(tasks_by_id)
                st.success("Added.")
                st.rerun()

# Prepare rows for display
rows = []
for t in tasks_by_id.values():
    due = t.due_date()
    rows.append(
        {
            "Done today": False,
            "Topic": t.topic,
            "Task": t.title,
            "URL": t.url,
            "Last done": t.last_done_date.isoformat(),
            "Confidence": int(t.confidence),  # grade (1..3)
            "Interval (d)": int(t.interval),
            "Due": due.isoformat(),
            "Status": status_for(due, today),
            "id": t.id,  # hidden stable key
        }
    )

# Apply filters
filtered = []
for r in rows:
    topics_ok = (ALL in selected_topics) or (r["Topic"] in selected_topics)
    status_ok = (ALL in selected_status) or (r["Status"] in selected_status)
    conf_ok = conf_min <= r["Confidence"] <= conf_max
    if topics_ok and status_ok and conf_ok:
        filtered.append(r)

# Metrics
overdue_n = sum(1 for r in rows if r["Status"] == "Overdue")
today_n = sum(1 for r in rows if r["Status"] == "Due today")
upcoming_n = sum(1 for r in rows if r["Status"] == "Upcoming")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Total", len(rows))
c2.metric("Overdue", overdue_n)
c3.metric("Due today", today_n)
c4.metric("Upcoming", upcoming_n)

st.divider()

# Quick-filter toggle: show only tasks needing attention now
if "show_urgent" not in st.session_state:
    st.session_state.show_urgent = False

urgent_label = "Due & Overdue only" if not st.session_state.show_urgent else "Show all tasks"
urgent_type = "secondary" if not st.session_state.show_urgent else "primary"
if st.button(urgent_label, type=urgent_type):
    st.session_state.show_urgent = not st.session_state.show_urgent
    st.rerun()

if st.session_state.show_urgent:
    filtered = [r for r in filtered if r["Status"] in ("Overdue", "Due today")]

st.subheader("Tasks")
st.write("Set **Confidence** (grade), tick **Done today**, then click **Save updates**.")

df = pd.DataFrame(filtered)
if df.empty:
    st.info("No tasks match your filters.")
else:
    df = df.set_index("id")

    # Days left
    due_dt = pd.to_datetime(df["Due"])
    df["Days left"] = (due_dt - pd.Timestamp(today)).dt.days

    df = df.sort_values(
        by=["Days left", "Due", "Topic", "Task"],
        ascending=[True, True, True, True],
    )

    # Confidence shown as "1 🤕", "2 😐", "3 😎" so click-to-sort works
    num_to_emo = {1: "🤕", 2: "😐", 3: "😎"}
    df["Confidence"] = df["Confidence"].astype(int).map(lambda n: f"{n} {num_to_emo[n]}")

    # Display order
    df = df[
        ["Done today", "Topic", "Task", "URL", "Last done", "Confidence", "Interval (d)", "Days left", "Due", "Status"]
    ]

    edited = st.data_editor(
        df,
        hide_index=True,
        use_container_width=True,
        column_config={
            "URL": st.column_config.LinkColumn("URL", display_text="open"),
            "Done today": st.column_config.CheckboxColumn("Done today"),
            "Days left": st.column_config.NumberColumn("Days left"),
            "Interval (d)": st.column_config.NumberColumn("Interval (d)", help="Current spaced repetition interval"),
            "Confidence": st.column_config.SelectboxColumn(
                "Confidence",
                options=["1 🤕", "2 😐", "3 😎"],
                help="Grade used when you mark the task as done today",
            ),
        },
        # editable only: Done today + Confidence
        disabled=["Topic", "Task", "URL", "Last done", "Interval (d)", "Days left", "Due", "Status"],
    )

    if st.button("Save updates", type="primary"):
        changed = 0

        for tid, r in edited.iterrows():
            if tid not in tasks_by_id:
                continue

            # parse "1 🤕" -> 1
            new_grade = int(str(r["Confidence"]).strip()[0])

            # allow user to change default grade
            if new_grade != tasks_by_id[tid].confidence:
                tasks_by_id[tid].confidence = new_grade
                changed += 1

            # apply spaced repetition progression only when actually reviewed today
            if bool(r["Done today"]):
                t = tasks_by_id[tid]
                t.last_done = today.isoformat()
                schedule_next(t, new_grade)
                changed += 1

        save_tasks(tasks_by_id)
        st.success(f"Saved. Updates applied: {changed}")
        st.rerun()