# DormFix Spaces

**Cornell SYSEN 5151 · Fall 2026 · Team 3**

DormFix helps residents report routine maintenance in student housing. A resident chooses a room and appliance, a manager assigns a technician, and the resident reviews the repair before closing the ticket. The equipment record keeps the repair history.

## Start the app

1. Install [Python 3.12](https://www.python.org/downloads/) with SQLite support. A standard installation includes SQLite. No package installation, API key or model server is needed.
2. Use **Code → Download ZIP** on GitHub and extract the entire archive, or clone this repository. Open a terminal in the folder containing `run.py`.
3. Run one of the commands below. On Windows you can also double-click **Start DormFix.bat**.

| Platform | Start with a clean session | Resume the latest session |
| --- | --- | --- |
| Windows | `py -3 run.py --fresh` | `py -3 run.py` |
| macOS or Linux | `python3 run.py --fresh` | `python3 run.py` |

Keep the terminal open. The launcher opens a browser and prints the local URL, usually `http://127.0.0.1:8770/`. If the browser stays closed, copy the address printed after **DormFix is ready**. Stop the server with **Ctrl+C**.

## Try a repair from start to finish

Use the desktop browser and switch roles in the same window. Start a fresh session so the dishwasher has no open request.

| Role | What to do | What to check |
| --- | --- | --- |
| Alex Resident | Open **1B1B → Kitchen → Dishwasher (DFX-201) → Report this device**. Select **Will not drain**, enter `After 3 PM` for availability, then choose **Review request → Confirm & submit**. | Save the new ticket ID. The report identifies the kitchen and dishwasher. |
| Manager | Open the ticket, select **Taylor Technician**, keep **Normal** priority and click **Assign technician**. | Taylor can see the assignment. |
| Technician | Click **Start repair**. Enter `Cleared the drain filter and tested the cycle.` as the repair note. Click **Mark repair complete**. | The ticket waits for resident confirmation. |
| Resident | Read the repair note and choose **Confirm resolved**. Open **Dishwasher DFX-201** from the reported location. | The ticket is closed. **Service history** includes the new repair alongside any sample record. |

If the issue returns, reopen the ticket with a reason. Check that the original ID and earlier events are still present.

## Verify the build

From the same folder, run `py -3 -m unittest discover -s tests -v` on Windows or `python3 -m unittest discover -s tests -v` on macOS or Linux. The eight tests use temporary SQLite databases and local HTTP servers. A successful run ends with **OK**.

[Acceptance checks](SPEC.md) cover repeated submissions, assignments, repair confirmation, room and device access, map markings, equipment registration and reopening.

## Sessions and limits

- **Start fresh** with `--fresh` or **tools/Start Fresh Demo.bat**. This creates a separate database under `data/` and preserves previous sessions. Use `--data-dir` to choose a different writable folder.
- **Port conflicts** can be resolved with `--port 0`. Use the printed address. Add `--no-browser` to run without launching a browser.
- **Privacy**. Role switching uses demonstration identities. Use fictitious data and keep the server on the local computer. The app is for routine maintenance and does not dispatch emergency services.
- **Assisted intake** uses local rules by default. An external model is optional. Leave `DORMFIX_LLM_URL` unset for the offline demo.

## Repository guide

| Path | Contents |
| --- | --- |
| [run.py](run.py) and [app/](app/) | Product launcher, HTTP routes, ticket workflow, SQLite storage and browser interface |
| [tests/](tests/) | Automated HTTP and persistence checks |
| [docs/environment.md](docs/environment.md) | Runtime details and the earlier toolchain plan |
| [docs/QR-LICENSE.txt](docs/QR-LICENSE.txt) | Third-party notices for the embedded QR encoder |
| [docs/walking-skeleton.md](docs/walking-skeleton.md) | Earlier Chapter 2 example. The root `app.py` and its stub packages belong to this example. |

## Team workflow

Make changes on a branch and open a pull request targeting `main`.
Obtain approval from at least one other team member before merging the pull request.
Each team member must make at least one commit personally.
