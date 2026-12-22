"""CSV downloads."""
import csv
import io

from fastapi.responses import Response


def safe(cell) -> str:
    """Stop spreadsheet apps from running a name like '=SUM(...)' as a formula."""
    s = "" if cell is None else str(cell)
    return "'" + s if s[:1] in "=+-@\t\r" else s


def csv_response(name: str, header, rows) -> Response:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})
