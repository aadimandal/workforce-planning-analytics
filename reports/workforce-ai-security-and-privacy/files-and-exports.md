# File ingestion and spreadsheet export assessment

All adversarial inputs were synthetic and used disposable databases. The comparison baseline was an archive of `e918cb2b21c7b0cccb9ec4dbb80fc8a3394311e1`. Rejections were checked against the entire database content, including the already approved roster and candidate state. The focused file, export and existing API suites passed **85 tests and eight subtests** in **11.44 seconds**. [Security regression](../../tests/test_security_files.py) · [Shared reader](../../src/tabular_input.py)

| Finding | Severity and reproduction | Remediation and observed outcome |
| --- | --- | --- |
| Rejected upload changes an active workspace | Medium. A `.sql` upload returned HTTP 400 but advanced the approved workspace revision from 2 to 3 and set `replacement_pending` to true. This interrupted the usable planning state despite file rejection. No SQL executed. | Both raw and canonical imports parse and validate before modifying state. The write transaction rechecks authorization and the preceding source/candidate revision, then commits replacement and import together. The identical SQL probe leaves revision 2, the replacement flag false and all other state unchanged. |
| Excess XLSX text accepted | Low. A values-only workbook containing a 32,768-character cell was accepted at the baseline. This exceeded the supported Excel cell size and lacked a per-cell application limit. | XLSX strings and value text are bounded to 32,767 characters before openpyxl reads the table. The identical probe is rejected. Existing CSV notes retain their explicit one-megabyte field limit. |
| Unexpected XML package parts accepted | Low. An otherwise valid workbook with a harmless `xl/activeX/activeX1.xml` part passed the old reader. This showed an overly broad allowance for XML parts. The probe exercised acceptance only. | The shared parser permits a defined values-only OOXML part set and rejects active-content types, extra parts, symbolic-link entries, invalid relationship targets, and external relationships. The same synthetic part now fails validation. An ordinary worksheet table and its internal relationship still load. |
| CSV escaping changes a rejected field's displayed value | Low. The legacy rejected-records CSV prefixes formula-triggering text with an apostrophe. This is an explicit spreadsheet escaping convention and changes the raw text available to downstream CSV readers. | The primary UI now downloads a rejection XLSX with literal typed strings and numerical record counts. Canary formulas, quotes, separators, whitespace, Unicode characters and legitimate apostrophes retain their exact text without an added prefix. The legacy CSV endpoint retains its documented escaping behavior for compatibility. |

## Controls and boundaries

The browser API accepts only CSV and XLSX. Business schema validation follows format preflight. CSV is UTF-8 text with consistent quoting and row widths. Filename extensions and meaningful MIME types are checked independently. Generic `application/octet-stream` is accepted for normal browser exports and still undergoes signature and structural checks. Known executable, database, PDF and archive signatures fail CSV intake. SQL script and shebang prefixes fail intake. A CSV business cell may contain arbitrary text, including instructions, without being interpreted as code. Column and cell contents confer no execution or approval authority.

XLSX is examined as a compressed container before openpyxl table parsing. All sheets are preflighted, including unselected sheets. The checks reject formulas, macro content, encryption, DTDs and entities, linked content, undeclared internal relationship targets, unsafe member paths, duplicate entries and unsupported compression. Images, drawings, embedded files and other nonessential package parts are excluded from the supported values-only input profile. Uploads never extract archive entries to the filesystem. Browser multipart processing may normalize a Windows filename to its basename. Application-level path-bearing filenames are rejected, and accepted names serve only as metadata in SQLite.

| Bound | Enforced value |
| --- | --- |
| Shared uploaded file | 25 MiB |
| Workforce file | 2 MiB, with at most 80 employees or 10,000 availability records |
| Expanded workbook size | 64 MiB across the complete archive |
| Archive count and worksheets | 512 entries and 24 worksheets |
| Table shape | 100,000 records, 256 columns and one million cells |
| XML structure | Four million elements, depth 64, explicit coordinate and physical-cell limits |
| Text | XLSX 32,767 characters per supported string/value, CSV 1,048,576 characters per field and 255 characters per unique header |

Rejected files produced zero changes to the approved and candidate database digest in the controlled raw-data, canonical-data and attachment tests. The API still stores valid original files in SQLite for authorized inspection and original-file recovery. An original CSV download preserves the originally supplied bytes and can therefore retain formula-like strings. Opening that original in another application is outside the generated, typed XLSX export path.

All generated main-application workbooks already use literal string cells for imported labels and audit text. The regression confirms that `=`, `+`, `-`, `@`, whitespace prefixes, Unicode variants, quoted URLs and `José O'Neil` remain exact strings while positive and negative numeric inputs remain numerical cells. The new rejection workbook is read-only at the API level, contains no formula tags, has visible sheets only, and has neither external-link nor macro parts. Financial arithmetic and saved-result reconciliation remain part of the full flagship and operational regression.

## Bounded resource measurements

Single-run preflight wall times on the local arm64 Mac exclude payload construction and transfer. A 25 MiB plus one-byte file was rejected in 0.000098 seconds, a 257-column CSV in 0.000448 seconds, a 100,001-record CSV in 0.015943 seconds, a 65,750-byte compressed workbook advertising over 64 MiB of expanded parts in 0.000318 seconds, and an excessive worksheet address in 0.000392 seconds. All five were rejected. These measurements establish these bounds on these payloads. They do not establish peak memory use or latency for every allowed one-million-cell input.

Parsing uses the bounded request or worker thread, without a separate operating-system process sandbox. This release has no antivirus or malware-signature service. File schemas and package allowlists address the tested content and allocation risks. Independent testing with additional Excel/LibreOffice exports, ZIP format edge cases and cold installations remains useful. Legacy standalone CLI and Streamlit CSV outputs were inventoried and are outside the competition FastAPI profile's generated-XLSX guarantee. [Resource receipt](../../outputs/local-evidence/workforce-ai-security-and-privacy/files-resource.json)

## Evidence receipts

Receipts are kept in ignored `outputs/local-evidence/workforce-ai-security-and-privacy/`. The baseline probe ran from an exported original commit with its own synthetic database. The post-remediation probe used the same generated cases.

| File | SHA-256 |
| --- | --- |
| `files-baseline.json` | `60d6c9258e6b3ab74438c452f464c3b3d5c7203e2f49c4052bdfefe7ee2a04ec` |
| `files-remediated.json` | `ab6aed077089778442155cd9935d049c804b0594c1986352d7949b27945784d6` |
| `files-resource.json` | `b72c0ba7ee411a97e5779019d44018e5b3c97932ce4f7df3c78710d379b2530d` |
| `files-tests-final.log` | `a1e09d4bc6bebb09355d702b576a7ba619ec02c3785a528efedf8e477350fddf` |

Additional expenditure was **$0**. No submitted document was executed, linked resource fetched, real credential used, external service attacked or source data transmitted by these checks.
