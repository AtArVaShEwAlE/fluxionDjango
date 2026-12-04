cd E:\fluxion_django
function Swap($path, $old, $new) {
    $full = (Resolve-Path $path).Path
    $text = [System.IO.File]::ReadAllText($full)
    $nl = if ($text.Contains("`r`n")) { "`r`n" } else { "`n" }
    $old = $old -replace "`r?`n", $nl
    $new = $new -replace "`r?`n", $nl
    if ($text.Contains($new)) { "SKIP  $path  (already applied)"; return }
    $n = ([regex]::Matches($text, [regex]::Escape($old))).Count
    if ($n -ne 1) { $head = $old.Substring(0, [Math]::Min(45, $old.Length)).Trim(); "SKIP  $path  (matches: $n)  $head"; return }
    [System.IO.File]::WriteAllText($full, $text.Replace($old, $new), (New-Object System.Text.UTF8Encoding($false)))
    "OK    $path"
}
function Rx($path, $pattern, $replacement, $marker) {
    $full = (Resolve-Path $path).Path
    $text = [System.IO.File]::ReadAllText($full)
    $nl = if ($text.Contains("`r`n")) { "`r`n" } else { "`n" }
    $replacement = $replacement -replace "`r?`n", $nl
    if ($text.Contains($marker)) { "SKIP  $path  (already applied)"; return }
    $n = [regex]::Matches($text, $pattern).Count
    if ($n -ne 1) { "SKIP  $path  (matches: $n)  regex"; return }
    [System.IO.File]::WriteAllText($full, [regex]::Replace($text, $pattern, $replacement.Replace('$', '$$')), (New-Object System.Text.UTF8Encoding($false)))
    "OK    $path"
}
Swap 'streaming\consumers.py' @'
from datasets.services import load_dataframe
'@ @'
from datasets.services import _row_range, load_dataframe
'@
Swap 'streaming\consumers.py' @'
        rows, error = await self.get_dataset_rows(data.get('dataset_id'), x_column, y_column)
'@ @'
        rows, error = await self.get_dataset_rows(data.get('dataset_id'), x_column, y_column,
                                                  data.get('row_from'), data.get('row_to'))
'@
Swap 'streaming\consumers.py' @'
    def get_dataset_rows(self, dataset_id, x_column, y_column):
'@ @'
    def get_dataset_rows(self, dataset_id, x_column, y_column, row_from=None, row_to=None):
'@
Swap 'streaming\consumers.py' @'
        for col in (x_column, y_column):
'@ @'
        try:
            df = _row_range(df, {'row_from': row_from, 'row_to': row_to})   # Live page: Rows from / to
        except ValueError as exc:
            return None, str(exc)

        for col in (x_column, y_column):
'@
Swap 'streaming\consumers.py' @'
            await asyncio.sleep(interval_ms / 1000)

    async def stream_rows(self, session_id, rows, interval_ms):
'@ @'
            await asyncio.sleep(interval_ms / 1000)
        await self.broadcast(session_id, 'stream_finished', {'session_id': session_id})

    async def stream_rows(self, session_id, rows, interval_ms):
'@
Swap 'streaming\consumers.py' @'
            await self.broadcast(session_id, 'error',
                                 {'message': f'Error streaming dataset: {exc}', 'session_id': session_id})
'@ @'
            await self.broadcast(session_id, 'error',
                                 {'message': f'Error streaming dataset: {exc}', 'session_id': session_id})
        else:
            await self.broadcast(session_id, 'stream_finished', {'session_id': session_id})
'@
Swap 'static\js\chart_guide.js' @'
    const GROUPS = [
'@ @'
    const LIVE_FAQ = [
        ['How do I start a live chart?', 'Open Live Charts, pick a data source (demo, your dataset or an API), choose a chart type and press Start Stream. Points arrive one by one and the newest point is highlighted, so you can follow what is added.'],
        ['Which chart types work on the live page?', 'Charts that show one stream of values: bar, horizontal bar, radar, line, area, sparkline, pie, doughnut, funnel, waterfall, Pareto, histogram, density, scatter and gauge. Charts that need several columns (stacked, combo, bubble, Gantt and similar) are only in Create Chart.'],
        ['How do I stream only some rows of my dataset?', 'Choose My Dataset, then fill in Rows from / to with row numbers. Use View file next to the dataset name to see the row numbers.'],
        ['Can I keep or share a live chart?', 'Press Save image to save the chart as a PNG. After it is saved, press Share image to send it with your device share menu, or copy it to paste anywhere. Live charts themselves are not stored.'],
        ['Why did my stream stop?', 'A demo stream ends after 2 minutes, a dataset stream after its last row and an API stream after 3 minutes or 60 requests. Press Start Stream to run it again.']
    ];

    const GROUPS = [
'@
Swap 'static\js\chart_guide.js' @'
            item.append(summary, answer);
            list.appendChild(item);
        });
    }
'@ @'
            item.append(summary, answer);
            list.appendChild(item);
        });
        LIVE_FAQ.forEach(function (q) {
            const item = document.createElement('details');
            item.className = 'faq-item';
            item.dataset.cat = 'live';
            const summary = document.createElement('summary');
            summary.textContent = q[0];
            const answer = document.createElement('div');
            answer.className = 'faq-answer';
            const p = document.createElement('p');
            p.textContent = q[1];
            answer.appendChild(p);
            item.append(summary, answer);
            list.appendChild(item);
        });
    }
'@
Swap 'templates\faq.html' @'
            <button type="button" class="fq-chip" data-cat="types" aria-pressed="false">Chart types</button>
'@ @'
            <button type="button" class="fq-chip" data-cat="types" aria-pressed="false">Chart types</button>
            <button type="button" class="fq-chip" data-cat="live" aria-pressed="false">Live charts</button>
'@
Swap 'tools\check_all.ps1' @'
python tools\test_rows.py 2>$null | Select-String 'FAIL|checks,'
'@ @'
python tools\test_rows.py 2>$null | Select-String 'FAIL|checks,'
python tools\test_live.py 2>$null | Select-String 'FAIL|checks,'
'@