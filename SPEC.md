# DormFix Spaces acceptance checks

The desktop demo covers routine student-housing repairs. Follow the [reviewer walkthrough](README.md#try-a-repair-from-start-to-finish) with fictional data. The checks below describe observable product behavior. They do not certify production readiness.

## Operational checks

| Scenario | Expected result | Automated evidence |
| --- | --- | --- |
| UC.1 · Review and submit | Previewing creates no ticket. Confirming the same request more than once yields one ticket and one creation event. | [Submission and concurrency](tests/test_presentation.py) |
| UC.2 · Assign a technician | A manager assigns an existing ticket. The assigned technician gains access to that repair's equipment record. | [Equipment permissions](tests/test_spatial.py) |
| UC.3 · Record a repair | Starting the job updates its status. Completing the work records a repair note and requests resident confirmation. | [Role transitions](tests/test_presentation.py) |
| UC.4 · Review and reopen | The resident sees the repair result. Confirmation closes the ticket. Reopening keeps its identity, earlier events and original location. | [Resolution and persistence](tests/test_spatial.py) |
| Report a fixture or surface | A marked location is recorded against the selected floor plan. Invalid combinations are rejected. | [Spatial rules](tests/test_spatial.py) |
| Register equipment | A manager can add a device to a particular room. It appears in the corresponding resident's unit. | [Registration](tests/test_spatial.py) |

## Data and boundaries

A report associates a resident, location, description or symptom and entry arrangements with a submission key. The service stores the ticket, its event history and any equipment or map snapshot in SQLite. Each fresh session uses a separate file.

[Assisted intake](app/intake_model/) suggests fields for the resident to review. Local rules work without a model endpoint. The resident confirms the request before creation. The demonstration role selector is intended for controlled review on one computer. It does not authenticate real residents.

The project excludes emergency dispatch, billing, rent integration and parts purchasing.
