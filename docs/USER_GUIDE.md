# User guide

## Administrator

### 1. Bring in your data

**Academic data → Import.** Choose one Excel workbook or several CSV files. **Download template** gives an example with every column.

- Sheets and columns are recognised by their usual names, so an existing file often works as it is: `Course Code`, `Subject ID` and `Code` all mean the same.
- You see a preview first: how many rows are new, changed or already there, and which rows have a problem and why. Nothing is saved until you confirm, and nothing at all is saved while a row has a problem.
- Importing the corrected file again updates records. It does not duplicate them.

| Sheet | Needed columns | Useful optional columns |
|---|---|---|
| Sections | Section, Department, Semester | Students, Home campus |
| Subjects | Code, Subject | Type |
| Faculty | Employee ID, Name | Email, Max periods per day, Max periods per week |
| Rooms | Room, Capacity | Type, Building, Campus |
| Requirements | Section, Subject code, Faculty ID | Periods per week, Periods per session, Lab, Joint class, Elective basket, Students taking it |
| Qualifications (optional) | Faculty ID, Subject code | |
| Availability (optional) | Faculty ID, Day, From, To | Kind: unavailable or preferred |
| Timings (optional) | Day, Period, From, To | Semester, Break |

Fill in **Joint class** with the same word for every section taught together, for example `EVS` for EVS306 and EVS406. Fill in **Elective basket** with the same word for electives that run at the same time.

To try the system first, use **Load demo university** in an empty database. **Delete all academic data** clears it again before you import the real data.

### 2. Check timings and rules

- **Day and period timings**: working days, periods and breaks for each semester.
- **Scheduling rules**: the limits that are never broken, and how important each quality is.

### 3. Generate

**Timetable → Generate.** Choose the whole university, a department, a semester or one section. Keep the automatic method; 30 seconds is a good start, and more time usually gives a better timetable. You can stop at any moment and keep the best one so far.

If the data makes a timetable impossible, the message says what to change.

The result is a draft. Only administrators see it.

### 4. Correct by hand

Select a class, then **Move or change room**. Green slots are safe. Every other slot says why it does not work. The penalty shows whether the change made the timetable better or worse.

### 5. Publish

**Publish** checks everything again and shows the timetable to faculty and students. *Classes count from* is the date from which room history counts it.

**Make corrections** opens an editable copy of the published timetable. **Drafts and versions** restores an older version.

### 6. Reports

| Question | Report |
|---|---|
| Which teachers and rooms are free now, or at another time? | Who is free |
| When can these people meet? | Find a meeting time |
| How many classes were held in LT202 this semester? | Room history |
| Are our rooms used well? | Room use |
| Who teaches how much? | Faculty workload |

Reports download as Excel, and *Who is free* also as CSV. Room history needs the dates of the term and its holidays: **Terms and holidays**. It counts the classes in the published timetable, not attendance.

### 7. Accounts

**Accounts → Add account.** A faculty account shows its own timetable when its email is the same as the email in **Faculty**.

## Faculty

**My timetable** shows today and the week. **Add to calendar** downloads a file for Google Calendar, Outlook or a phone. **Rooms and colleagues** shows who and which rooms are free.

## Student

Choose your section once; the device remembers it. Print, Excel and calendar downloads are above the timetable.
