# Testing

```powershell
cd backend
python -m unittest discover -s tests        # in-memory database, no setup needed

cd ..\optisched
npm run lint
npx tsc --noEmit
npm run build
```

The same checks run on every push (`.github/workflows/ci.yml`).

## Every constraint has a test

| Rule | Test in `backend/tests` |
|---|---|
| H1 no double booking | `test_faculty_section_and_room_are_never_double_booked` |
| H2 all periods scheduled | `test_required_periods_are_all_scheduled`, `test_reports_missing_periods` |
| H3 seats | `test_sixty_students_never_get_a_fifty_seat_room`, `test_room_capacity_insufficient_filtered` |
| H4 lab rooms | `test_labs_use_lab_rooms_in_consecutive_periods_without_spanning_lunch` |
| H5 qualification | `test_unqualified_faculty_assignment_rejected` |
| H6 unavailable hours | `test_unavailable_hours_are_respected` |
| H7 8-hour day | `test_nobody_has_a_day_longer_than_eight_hours`, `test_more_than_eight_hours_in_one_day_is_impossible` |
| H8 3 hours without a rest | `test_no_more_than_three_hours_of_continuous_teaching`, `test_four_continuous_hours_are_impossible` |
| H9 travel | `test_travel_time_between_campuses`, `test_impossible_travel_is_explained` |
| H10 daily and weekly limits | `test_daily_and_weekly_faculty_limits` |
| H12 joint classes | `test_joint_class_shares_time_room_and_teacher_but_keeps_its_codes`, `test_inconsistent_joint_class_is_rejected_with_advice` |
| H13 electives | `test_parallel_electives_run_together_in_different_rooms` |
| H14 published classes | `test_other_departments_published_classes_are_never_double_booked` |
| All rules together | `test_fully_packed_week_is_solved`, `test_template_imports_cleanly_and_demo_dataset_loads` |

## The checks that keep the experiments honest

- `test_detects_each_violation` damages a correct timetable in every way and expects the validator to notice, without help from the engine.
- `test_exact_model_and_evaluator_agree` puts timetables into the CP-SAT model and expects the same score as the evaluator.
- `test_incremental_scoring_matches_full_scoring` compares the fast scoring with a full one during 600 random moves.
- `test_manual_edit_score_matches_solver_score` scores the finished rows again and expects the engine's result.

The benchmark repeats the validator and the last check on every run and stops if they disagree.
