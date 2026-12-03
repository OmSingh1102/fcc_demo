---
title: UK company register extract (Companies House)
kind: company
countries: GBR
document: Company register extract, Certificate of incorporation
used_by: reader, checks
reader_note: Companies House prints the company number (8 digits; SC, NI, OC, SO, NC or R0 and 6 digits for Scotland, Northern Ireland and LLPs), the status (Active, Dissolved, Liquidation), the incorporation date, the registered office, the officers (directors, secretary) and the persons with significant control, each with the month and year of birth only and the nature of control in bands (more than 25% but not more than 50%, more than 50% but less than 75%, 75% or more).
number_format: [0-9]{8}|(SC|NI|OC|SO|NC|R0)[0-9]{6}
number_note: 8 digits, or SC, NI, OC, SO, NC or R0 and 6 digits
owner_threshold: 25
---
Source: public Companies House guidance (gov.uk), written for the demo; its facts were checked on 3 December 2026 (see CONTEXT_CHECKS.md). Not yet reviewed by compliance.

## How to recognise it
- The company overview Companies House publishes for every UK company, or the certificate of incorporation it issues ("The Registrar of Companies for England and Wales hereby certifies...").

## What it prints
- Company name and number, registered office address, company type (private limited company, LLP, PLC), status, incorporation date, nature of business (SIC code).
- Officers: each director and secretary with their role, nationality, country of residence and month and year of birth.
- People with significant control (PSC): each with the nature of their control.

## Rules
- A person with significant control holds more than 25% of the shares or votes, can appoint or remove most of the board, or has significant influence or control. Each one is identified: their ID is checked as a customer's.
- When nobody holds more than 25%, the senior managing official (a director) is identified instead.
- Only an Active company can be onboarded: Dissolved means it no longer exists; Liquidation or Administration means it is being wound up or rescued.
- The register prints the month and year of birth only: an owner's ID must show the same month and year.
- A company that owns the company (a corporate PSC) is followed up the chain to the people who own it.

## Signs of a fake
- A company number in the wrong format, or a full date of birth on the public register (it prints the month and year only).
- An extract dated after the company's dissolution that still says Active.
