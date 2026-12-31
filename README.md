# Data Scrambler

A browser tool that scrambles private data in CSV files. No server, install or dependencies. Data stays in your browser.

## Use
1. Open `index.html` in a browser.
2. Choose a CSV or TSV file, paste data, or try the sample.
3. Check the detected column types and suggested methods.
4. Preview, then download the scrambled CSV.

## Limits
- Column detection is a guess. Review every column.
- Columns set to "Keep as is" are copied unchanged.
- "Shuffle rows" keeps the real values, only in a different order.
- "Mask" leaves part of each value visible.
- This lowers risk but does not guarantee anonymity.
- Excel files must be saved as CSV (UTF-8) first.

## Test
    node test.js

## SQL Server databases
To scramble a restored database backup, see [sqlserver/README.md](sqlserver/README.md).
