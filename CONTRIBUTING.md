# Contributing

Run `python -m unittest`. Include a pair of invented raw schemas, reader first, and either a value the reader rejects or a short argument for compatibility. Use only synthetic field names and literals. No provider credentials or network calls are needed.

Useful small changes:

* Test an empty property name nested under a key containing a slash. Verify the pointer and the counterexample in both directions.
* Extend the finite oracle with nested nullable arrays and independent hand-labeled samples.
* Add a short migration recipe for a specific SDK with a link to official documentation and two synthetic raw schema fixtures.

Keep unsupported constraints explicit. A new keyword should come with a decision procedure, a witness test and a case where naïve sampling would silently pass. Preserve the directional API and document changes in both languages.
