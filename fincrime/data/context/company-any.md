---
title: Any country's company register extract
kind: company
countries: *
document: Company register extract, Certificate of incorporation
used_by: reader, checks
reader_note: a registry's extract or certificate for a company of any country: read the company's name and registration number, its status, the incorporation date, the registered office, its directors and its owners (beneficial owners) with their shares, as printed.
owner_threshold: 25
bad_status: dissolved, liquidation, struck off, removed, administration, closed, inactive
new_company_months: 3
---
Source: FATF's beneficial ownership guidance, the EU's anti-money laundering directive (EU) 2015/849 and its Anti-Money Laundering Regulation (EU) 2024/1624, written for the demo; its facts were checked on 3 December 2026 (see CONTEXT_CHECKS.md). Not yet reviewed by compliance.

## Rules
- The beneficial owners are the people who ultimately own or control the company: in the EU and the UK, more than 25% of the shares or voting rights (25% plus one share); from 10 July 2027 the EU's Anti-Money Laundering Regulation (EU) 2024/1624 sets 25% or more. Each one is identified.
- When nobody passes that line, the senior managing official (a director or the chief executive) is identified instead.
- A company that no longer trades (dissolved, struck off, in liquidation) cannot be onboarded.
- Where the country has its own entry (a number format, its registry's bands), that entry decides; this one is the general rule for a country with none.

## A company that cannot be onboarded
- bad_status above: a status holding one of these words fails the company status check (a country's own entry may give its registry's words; without them, these apply). A status that is neither one of these nor Active goes to an analyst.
- new_company_months above: a company incorporated fewer months ago than this gets a note for the analyst, not a failure (a country's own entry may set its own; 0 is no note). An incorporation date still to come fails.
