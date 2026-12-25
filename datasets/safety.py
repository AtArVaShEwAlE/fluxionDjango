"""Upload size caps and safe CSV download."""
import csv
import io
import zipfile

MAX_ROWS = 200_000
MAX_COLUMNS = 500
MAX_UNZIPPED = 150 * 1024 * 1024   # an .xlsx is a zip: a small file can unpack to gigabytes
RISKY = ('=', '+', '-', '@', '\t', '\r')


def check_zip(path):
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            if sum(item.file_size for item in archive.infolist()) > MAX_UNZIPPED:
                raise ValueError('The workbook is too large when unpacked.')


def check_shape(df):
    if len(df) > MAX_ROWS or len(df.columns) > MAX_COLUMNS:
        raise ValueError(f'The limit is {MAX_ROWS:,} rows and {MAX_COLUMNS} columns.')


def _safe(cell):
    """A spreadsheet runs a cell like =cmd() as a formula. A leading ' makes it text."""
    if not cell.startswith(RISKY):
        return cell
    try:
        float(cell.replace(',', ''))   # -5 and +3.2 are numbers, not formulas
        return cell
    except ValueError:
        return "'" + cell


def safe_csv(raw):
    """The same bytes if no cell is risky, else a cleaned copy."""
    encoding = 'utf-8-sig' if raw.startswith(b'\xef\xbb\xbf') else 'utf-8'
    try:
        text = raw.decode(encoding)
    except UnicodeDecodeError:
        encoding = 'latin-1'
        text = raw.decode(encoding)
    csv.field_size_limit(len(text) + 1)
    rows = list(csv.reader(io.StringIO(text, newline='')))
    clean = [[_safe(cell) for cell in row] for row in rows]
    if clean == rows:
        return raw
    out = io.StringIO()
    csv.writer(out).writerows(clean)
    return out.getvalue().encode(encoding)
