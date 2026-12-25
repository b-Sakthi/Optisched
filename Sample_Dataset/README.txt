OptiSched sample data
=====================
All records here are synthetic. They are not data of Alliance University.

OptiSched_Demo_Dataset.xlsx
  Two campuses, 27 sections, 83 subjects, 40 faculty, 24 rooms, 206 weekly requirements, with
  joint classes, open electives and labs. This is what "Load demo university" imports.
  Created by:  python -m scripts.make_dataset   (in backend/)

classes.csv, subjects.csv, faculty.csv, faculty_subjects.csv, rooms.csv, requirements.csv,
time_slots.csv
  The first sample set: 20 sections on one campus. Notes:
  - A lab row with sessions_per_week=1 and duration_periods=2 is one double period a week.
  - Some teachers have more periods than their own limits in faculty.csv (for example Faculty A,
    30 periods with a limit of 20). OptiSched reports this instead of generating a timetable.
    Raise the limits in Faculty to use this set.
