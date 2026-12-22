# Samples

Everything here is synthetic. No real game was tested.

- [Build report](build-1047-report.md): what **Copy as Markdown** produces, including the Critical defect that blocks the build.
- [Failure evidence](failure): what CI keeps when a browser test fails. The failure was staged. A temporary test expected Ready after recording a failure, so the [traceback](failure/traceback.txt) and [screenshot](failure/screenshot.png) show a correct application and a wrong expectation. The test was then removed and the suite passed. Real runs also save the page HTML, address, browser console and server log.
