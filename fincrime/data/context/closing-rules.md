---
title: Closing rules
kind: rules
countries: *
used_by: checks
close_no_hit: yes
clear_confidence: 90
clear_needs_dob_differs: yes
always_person: Sanctions, PEP
---
The client's rules for what the console may decide without a person. The header lines decide; the words below explain them. A country can have rules of its own (a new entry with its code): its rules then decide for its customers.

Source: the console's defaults, written for the demo; the client writes its own.

## When a case closes without a person
- No watchlist record matched the name, and every check on the ID passed.

## When the AI screening rule clears a hit
- The AI says false positive and is at least 90% sure,
- and the record's date of birth differs from the ID's (a record with no date, or the same date or year, goes to a person),
- and every check on the ID passed.

## What always goes to a person
- A sanctions or PEP record, whatever the AI says: the cost of a wrong clear is too high.

## What stays on Settings
- Whether the console closes cases by itself at all (a switch for operations), the share of those cases kept back for a person as a QC sample, and whether the ID vendor must approve the document first.
