---
title: US driving licence and state ID card
kind: document
countries: USA
document: Driving licence, National ID card
used_by: reader, decision
date_order: month first
reader_note: issued by a state (name the state); no MRZ, a PDF417 barcode on the back; dates MM/DD/YYYY; the number's format and the validity (often 4 to 8 years, ending on a birthday) are each state's own; a star marks a REAL ID; cards of holders under 21 are often vertical.
fields: Document number, Surname, Given names, Address, Date of birth, Date of issue, Date of expiry, Sex, Height, Eye colour
rejects_on: expired, image_signs
photo_tips: the front of the licence or state ID card, laid flat, with no holder or sleeve over it
---
Source: the AAMVA DL/ID Card Design Standard (the card and its PDF417 barcode); the states' motor vehicle agencies for each state's number and validity; the REAL ID Act of 2005 for the star. Written for the demo from public knowledge; its facts were checked on 3 December 2026 (see CONTEXT_CHECKS.md). Not yet reviewed by compliance.

## How to recognise it
- Issued by a state's motor vehicle agency (DMV, BMV, MVA), the state's name across the top. A state ID card looks the same without driving privileges. The US has no national ID card: a "National ID card" read as American is a state ID card.

## What it prints
- Number (DL or ID), class, dates of birth, issue and expiry (MM/DD/YYYY), name (often surname first), address, sex, height, eye colour and a photo. The back's PDF417 barcode (AAMVA standard) carries the same fields.

## Rules
- Validity is set by each state (commonly 4 to 8 years) and often ends on the holder's birthday.
- REAL ID cards carry a star in the top corner; cards marked NOT FOR REAL ID or FEDERAL LIMITS APPLY are still identity documents.
- The printed address can be out of date: a state may issue a separate change-of-address card, or none.
- Cards of holders under 21 are vertical in many states and print the dates the holder turns 18 and 21.

## Signs of a fake
- A state's own published sample card (holder SAMPLE or SAMPLECARD, a sample number) presented as a customer's.
- Front fields that the back's barcode does not repeat.
