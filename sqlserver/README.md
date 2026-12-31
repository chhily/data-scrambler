# SQL Server backup scrambler

Scrambles a **restored copy** of a database. Never point it at a live database.

**Status:** the scrambling rules are unit tested. The database code has NOT been run against a real SQL Server. Try it on a small test database first.

## Setup
Install Python 3.9+ and Microsoft ODBC Driver 18 for SQL Server, then:

    pip install -r requirements.txt

## Easy way: the screen
Restore your copy (step 1 below). Then on Windows, double-click `start.bat`. On other systems run `python ui.py`. A page opens in your browser: connect, check the columns, preview, apply.

You still need Python and the ODBC driver installed once.

## Command line steps
1. Restore the backup under a new name ending in `_scramble`. In SSMS: right-click Databases, Restore Database, and change the destination name. Check the Files page so it does not use the live database's file paths.
2. Make a plan (contains column names, no data):

       python scramble_db.py plan --database Shop_scramble

3. Edit `plan.json`. Methods: `fake`, `mask`, `jitter`, `redact`, `null`, `keep`.
4. Preview (prints real values on your screen):

       python scramble_db.py preview --database Shop_scramble

5. Apply:

       python scramble_db.py apply --database Shop_scramble

Add `--server NAME` for another server, `--user NAME` for a SQL login.

## Before you share it
A `.bak` of the scrambled copy can still contain old values in its log and unused pages.
Share a **data export** instead, such as a BACPAC (SSMS: Tasks, Export Data-tier Application), and import it to check it.

Also check what the script does not touch: binary, XML, JSON inside text set to `keep`, key columns, database users, and text written inside views or stored procedures.

## Limits
- Primary and foreign key columns default to `keep`. Check them: a phone or national ID used as a key is private.
- Links without a foreign key are not checked. Give those columns the same kind and method.
- Stops if the database has temporal tables or change data capture.
- Runs as one transaction, so a large database needs plenty of log space.
- Unique constraints on names, dates or masked values can make an update fail. Everything is then rolled back.
- Preview values differ from the final ones, because each run uses a new random secret.

## Test
    python -m unittest
