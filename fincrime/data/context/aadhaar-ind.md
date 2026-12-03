---
title: Aadhaar card
kind: document
countries: IND
document: Aadhaar card
used_by: reader, decision, checks
date_order: day first
reader_note: 12-digit number printed in three groups of four, never starting with 0 or 1, its last digit a Verhoeff check digit; a masked copy shows only the last four (XXXX XXXX 1234); no expiry date and no MRZ; issued at any age; the address, with an S/O, D/O, W/O or C/O line naming a relative, is on the back.
fields: Full name, Date of birth, Sex, Document number
number_format: [2-9][0-9]{11}|X{8}[0-9]{4}
number_note: 12 digits not starting with 0 or 1, or XXXX XXXX and the last 4 on a masked copy
number_check: verhoeff
rejects_on: image_signs
mask_number: yes
photo_tips: the front of the card, with your photo and the 12-digit number; a masked Aadhaar (only the last four digits showing) is fine, and so is a clear photo of the printed e-Aadhaar letter
---
Source: UIDAI (uidai.gov.in), which issues Aadhaar: the card, e-Aadhaar, the secure QR code and masked Aadhaar; the Verhoeff scheme for the number's check digit. Written for the demo from public knowledge; its facts were checked on 3 December 2026 (see CONTEXT_CHECKS.md). Not yet reviewed by compliance.

## How to recognise it
- Issued by UIDAI (Unique Identification Authority of India): a paper letter, a PVC card or e-Aadhaar (a PDF). Newer ones carry a digitally signed secure QR code.

## What it prints
- Front: name, date of birth (older cards may print only the year), gender, photo, the 12-digit number; sometimes a 16-digit Virtual ID (VID).
- Back: the address, often starting S/O (son of), D/O, W/O (wife of) or C/O (care of) and a relative's name, with landmarks (Near …, Opp. …).

## Rules
- No expiry and no minimum age: an Aadhaar never expires and children have one.
- The last digit is a Verhoeff check digit: a number that fails it was misread or made up.
- Aadhaar proves identity and address, not citizenship; UIDAI says it is not a proof of the date of birth, so take the date as declared.
- Keep only a masked copy (the first eight digits hidden): mask_number. The console masks the number as soon as the checks that need it have run (its format, the check digit, the other applications), in everything the case keeps and on the image; the other applications are still compared, on a keyed fingerprint of the number.
- The secure QR code, or the offline e-KYC XML, can be checked against UIDAI's signature: the strongest check of an Aadhaar.

## Signs of a fake
- A number starting with 0 or 1, or failing its check digit; a QR code whose data differs from the print; mixed fonts in the number.
