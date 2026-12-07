"""The context layer: what the team knows about identity documents, names,
addresses and fraud, written down as markdown the AI reads.

A workflow (upload, read, check, screen, decide) is easy to copy; the team's
knowledge of each country's documents and conventions is not. So that
knowledge lives here, as text a compliance person can read and change, not
in code:

- One entry per file in data/context/ (the files are each entry's first
  version). An entry starts with a short header between --- lines (its
  title, kind, the countries it covers, which document types, who uses it,
  and for a document the rules the checks hold it to), then the knowledge
  itself in markdown.
- The QC lead saves a new version of an entry, or adds an entry (a new
  country, a new fraud pattern) in the console. Saved versions are stored
  (StateStore kind "context"); none is overwritten. The context layer as a
  whole is numbered C1 (the files), C2 after the first save, and so on; a
  case records the number it was read and decided under.
- The AI reading an ID is given each document entry's one-line reader note
  and the fraud entries; the AI deciding a watchlist hit is given the
  entries that match the person (their document, their country's names and
  addresses, and the analysts' lessons). The checks hold a document to its
  entry's rules: the number's format, its check digit, how many years it runs
  from issue to expiry. A document entry also says what rejects that document
  by itself (rejects_on: fincrime/auto_reject) and what to tell a customer
  whose photo of it could not be used (photo_tips: fincrime/photo_request),
  and the case keeps which entry and version decided. A fraud entry may ask
  for every new ID to be compared with the other applications
  (compares: number, fincrime/across): one document on two people's
  applications goes to a person. A company entry (kind company,
  fincrime/kyb) says what a country's company register extract prints, its
  number's format and the share over which an owner must be identified
  (owner_threshold). A rules entry (kind rules, fincrime/decision_rules)
  holds the client's decision rules: when a case closes without a person,
  when a hit may be cleared, which lists always go to a person, and the risk
  methodology; Settings keeps only the operational switches.
- It learns from the cases (fincrime/lessons): an analyst's correction of the
  AI, a case closed although a rule flagged its ID, a fake ID reported, each
  comes in as a lesson; the QC lead approves it into an entry (a new version
  like any other) or dismisses it.

Nothing here calls a model. The state is module-level, loaded from the files
at import and again by the app with the saved versions (load).
"""
import re
from datetime import date
from pathlib import Path

from markupsafe import Markup, escape

KIND = "context"
DIR = Path(__file__).parent / "data" / "context"
KINDS = (("document", "Documents"), ("names", "Names"), ("addresses", "Addresses"), ("fraud", "Fraud signs"),
         ("lessons", "Lessons from analysts"), ("company", "Company documents"), ("rules", "Decision rules"),
         ("messages", "Customer messages"))
USES = (("reader", "the AI reading an ID"), ("decision", "the AI deciding a watchlist hit"), ("checks", "the document checks"),
        ("customers", "what customers are told"))
CHECKS = ("verhoeff", "dvla")
HEADER_KEYS = ("title", "kind", "countries", "document", "used_by", "reader_note", "fields", "number_format", "number_note",
               "number_check", "valid_years", "date_order", "rejects_on", "photo_tips", "compares", "owner_threshold",
               "new_company_months", "close_no_hit", "clear_confidence", "clear_needs_dob_differs", "always_person", "risk_high", "risk_medium",
               "high_risk_countries", "sanctions_words", "pep_words", "adverse_media_words", "fraud_findings", "min_number",
               "bad_status", "fraud_action", "edd_on", "us_person_check", "pep_approver", "sla_hours", "sla_edd_days",
               "qc_closed_pct", "poa_required", "poa_max_months", "restricted_countries",
               # how a watchlist hit is decided (fincrime/hit_rules) and the sanctioned and prohibited places (fincrime/places)
               "strong_reasons", "weak_reasons", "weak_needed", "year_gap_min", "legal_forms", "name_particles", "needs_source",
               "person_only", "inconclusive_min_hits", "inconclusive_countries", "inconclusive_unless_id_from", "inconclusive_by",
               "sanctioned_countries", "prohibited_countries", "sanctioned_regions", "prohibited_regions",
               # a names entry: the father's name is part of the person's name; a company entry: a register search needs its screenshot
               "father_in_name", "register_screenshot",
               # a document entry: its number is kept masked (fincrime/masking); a rules entry: the documents accepted
               "mask_number", "accepted_documents",
               # who does each step of the client's process, and the choices its forms offer (fincrime/escalation)
               "escalation_pic", "edd_pic", "skopenow_by", "qc_by", "payout_by", "fraud_typologies", "typology_of",
               "skopenow_compare", "qc_errors",
               # the risk a decided watchlist hit carries (fincrime/hit_rules)
               "hit_risk_cleared", "hit_risk_high", "hit_risk_other")
ID_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
MIN_BODY = 40

# ISO 3166 alpha-3 codes, with the names, alpha-2 codes and words a document
# prints for its country or nationality (a standard, like the MRZ's).
COUNTRIES = {
    "USA": ("United States", "US", "United States of America", "U.S.A.", "America", "American"),
    "GBR": ("United Kingdom", "GB", "UK", "Great Britain", "British", "British Citizen", "England", "Scotland", "Wales"),
    "IND": ("India", "IN", "Indian", "Bharat"),
    "VNM": ("Vietnam", "VN", "Viet Nam", "Vietnamese", "Socialist Republic of Viet Nam"),
    "CAN": ("Canada", "CA", "Canadian"), "AUS": ("Australia", "AU", "Australian"),
    "NZL": ("New Zealand", "NZ", "New Zealander"), "IRL": ("Ireland", "IE", "Irish"),
    "FRA": ("France", "FR", "French", "Francaise", "Republique Francaise"), "DEU": ("Germany", "DE", "D", "German", "Deutsch"),
    "SWE": ("Sweden", "SE", "Swedish", "Sverige"), "ITA": ("Italy", "IT", "Italian"), "NLD": ("Netherlands", "NL", "Dutch"),
    "ESP": ("Spain", "ES", "Spanish", "Espana"), "PRT": ("Portugal", "PT", "Portuguese"),
    "MEX": ("Mexico", "MX", "Mexican", "Estados Unidos Mexicanos"), "BRA": ("Brazil", "BR", "Brazilian", "Brasil"),
    "ARG": ("Argentina", "AR", "Argentine", "Argentinian"), "COL": ("Colombia", "CO", "Colombian"),
    "PER": ("Peru", "PE", "Peruvian"), "CHL": ("Chile", "CL", "Chilean"), "VEN": ("Venezuela", "VE", "Venezuelan"),
    "ECU": ("Ecuador", "EC", "Ecuadorian"), "BOL": ("Bolivia", "BO", "Bolivian"), "URY": ("Uruguay", "UY", "Uruguayan"),
    "PRY": ("Paraguay", "PY", "Paraguayan"), "GTM": ("Guatemala", "GT", "Guatemalan"), "CUB": ("Cuba", "CU", "Cuban"),
    "DOM": ("Dominican Republic", "DO", "Dominican"),
    "SAU": ("Saudi Arabia", "SA", "Saudi"), "ARE": ("United Arab Emirates", "AE", "UAE", "Emirati"),
    "EGY": ("Egypt", "EG", "Egyptian"), "JOR": ("Jordan", "JO", "Jordanian"), "IRQ": ("Iraq", "IQ", "Iraqi"),
    "SYR": ("Syria", "SY", "Syrian"), "LBN": ("Lebanon", "LB", "Lebanese"), "KWT": ("Kuwait", "KW", "Kuwaiti"),
    "QAT": ("Qatar", "QA", "Qatari"), "OMN": ("Oman", "OM", "Omani"), "BHR": ("Bahrain", "BH", "Bahraini"),
    "YEM": ("Yemen", "YE", "Yemeni"), "MAR": ("Morocco", "MA", "Moroccan"), "DZA": ("Algeria", "DZ", "Algerian"),
    "TUN": ("Tunisia", "TN", "Tunisian"), "LBY": ("Libya", "LY", "Libyan"), "SDN": ("Sudan", "SD", "Sudanese"),
    "PAK": ("Pakistan", "PK", "Pakistani"), "BGD": ("Bangladesh", "BD", "Bangladeshi"),
    "CHN": ("China", "CN", "Chinese", "People's Republic of China"), "HKG": ("Hong Kong", "HK"),
    "TWN": ("Taiwan", "TW", "Taiwanese"), "SGP": ("Singapore", "SG", "Singaporean", "Republic of Singapore"),
    "MAC": ("Macao", "MO", "Macau"), "JPN": ("Japan", "JP", "Japanese"), "KOR": ("South Korea", "KR", "Korea", "Korean"),
    "PHL": ("Philippines", "PH", "Filipino"), "IDN": ("Indonesia", "ID", "Indonesian"), "MYS": ("Malaysia", "MY", "Malaysian"),
    "RUS": ("Russia", "RU", "Russian", "Russian Federation"), "UKR": ("Ukraine", "UA", "Ukrainian"),
    "NGA": ("Nigeria", "NG", "Nigerian"),
    "IRN": ("Iran", "IR", "Iranian", "Islamic Republic of Iran"), "PRK": ("North Korea", "KP", "DPRK", "Democratic People's Republic of Korea"),
    "SSD": ("South Sudan", "SS", "South Sudanese"), "SOM": ("Somalia", "SO", "Somali"),
    "COD": ("Democratic Republic of the Congo", "CD", "DR Congo", "DRC", "Congo-Kinshasa"),
    "MMR": ("Myanmar", "MM", "Burma", "Burmese"), "LKA": ("Sri Lanka", "LK", "Sri Lankan"), "NPL": ("Nepal", "NP", "Nepali"),
}
# The rest of ISO 3166-1, so every country's ID is known by its country (plus Kosovo, whose user-assigned XKX is used
# widely and whose passports print RKS). Names and nationality words only: their two-letter codes would collide with
# the abbreviations a US address prints (GA, AL, PA, ME...). A word two countries share stays out (Dominican is the
# Dominican Republic's above; Congolese could be either Congo). Added after the table above, so its words keep their
# countries.
COUNTRIES.update({
    # Africa
    "AGO": ("Angola", "Angolan"), "BEN": ("Benin", "Beninese"), "BWA": ("Botswana", "Motswana", "Batswana", "Botswanan"),
    "BFA": ("Burkina Faso", "Burkinabe", "Burkinabé"), "BDI": ("Burundi", "Burundian"),
    "CPV": ("Cabo Verde", "Cape Verde", "Cape Verdean", "Cabo Verdean"), "CMR": ("Cameroon", "Cameroonian", "Cameroun"),
    "CAF": ("Central African Republic", "Central African"), "TCD": ("Chad", "Chadian", "Tchad"),
    "COM": ("Comoros", "Comoran", "Comorian"), "COG": ("Congo", "Republic of the Congo", "Congo-Brazzaville"),
    "CIV": ("Côte d'Ivoire", "Cote d'Ivoire", "Ivory Coast", "Ivorian"), "DJI": ("Djibouti", "Djiboutian"),
    "GNQ": ("Equatorial Guinea", "Equatoguinean", "Equatorial Guinean"), "ERI": ("Eritrea", "Eritrean"),
    "SWZ": ("Eswatini", "Swaziland", "Swazi"), "ETH": ("Ethiopia", "Ethiopian"), "GAB": ("Gabon", "Gabonese"),
    "GMB": ("Gambia", "The Gambia", "Gambian"), "GHA": ("Ghana", "Ghanaian"), "GIN": ("Guinea", "Guinean"),
    "GNB": ("Guinea-Bissau", "Bissau-Guinean"), "KEN": ("Kenya", "Kenyan"), "LSO": ("Lesotho", "Basotho", "Mosotho"),
    "LBR": ("Liberia", "Liberian"), "MDG": ("Madagascar", "Malagasy"), "MWI": ("Malawi", "Malawian"), "MLI": ("Mali", "Malian"),
    "MRT": ("Mauritania", "Mauritanian"), "MUS": ("Mauritius", "Mauritian"), "MYT": ("Mayotte", "Mahoran"),
    "MOZ": ("Mozambique", "Mozambican", "Moçambique"), "NAM": ("Namibia", "Namibian"), "NER": ("Niger", "Nigerien"),
    "REU": ("Réunion", "Reunion"), "RWA": ("Rwanda", "Rwandan"),
    "SHN": ("Saint Helena, Ascension and Tristan da Cunha", "Saint Helena", "St Helena", "Ascension Island", "Tristan da Cunha"),
    "STP": ("São Tomé and Príncipe", "Sao Tome and Principe", "Santomean"), "SEN": ("Senegal", "Senegalese"),
    "SYC": ("Seychelles", "Seychellois"), "SLE": ("Sierra Leone", "Sierra Leonean"), "ZAF": ("South Africa", "South African"),
    "TZA": ("Tanzania", "United Republic of Tanzania", "Tanzanian"), "TGO": ("Togo", "Togolese"), "UGA": ("Uganda", "Ugandan"),
    "ESH": ("Western Sahara", "Sahrawi"), "ZMB": ("Zambia", "Zambian"), "ZWE": ("Zimbabwe", "Zimbabwean"),
    # The Americas and the Caribbean
    "AIA": ("Anguilla", "Anguillan"), "ATG": ("Antigua and Barbuda", "Antigua", "Antiguan"), "ABW": ("Aruba", "Aruban"),
    "BHS": ("Bahamas", "The Bahamas", "Bahamian"), "BRB": ("Barbados", "Barbadian", "Bajan"), "BLZ": ("Belize", "Belizean"),
    "BMU": ("Bermuda", "Bermudian"), "BES": ("Bonaire, Sint Eustatius and Saba", "Caribbean Netherlands", "Bonaire"),
    "CYM": ("Cayman Islands", "Caymanian"), "CRI": ("Costa Rica", "Costa Rican"), "CUW": ("Curaçao", "Curacao"),
    "DMA": ("Dominica",), "SLV": ("El Salvador", "Salvadoran", "Salvadorean"),
    "FLK": ("Falkland Islands", "Falklands", "Falkland Islander"), "GUF": ("French Guiana", "Guyane", "French Guianese"),
    "GRL": ("Greenland", "Greenlandic", "Greenlander"), "GRD": ("Grenada", "Grenadian"), "GLP": ("Guadeloupe", "Guadeloupean"),
    "GUY": ("Guyana", "Guyanese"), "HTI": ("Haiti", "Haitian", "Haïti"), "HND": ("Honduras", "Honduran"),
    "JAM": ("Jamaica", "Jamaican"), "MTQ": ("Martinique", "Martiniquais"), "MSR": ("Montserrat", "Montserratian"),
    "NIC": ("Nicaragua", "Nicaraguan"), "PAN": ("Panama", "Panamanian", "Panamá"), "PRI": ("Puerto Rico", "Puerto Rican"),
    "BLM": ("Saint Barthélemy", "Saint Barthelemy", "St Barts"),
    "KNA": ("Saint Kitts and Nevis", "St Kitts and Nevis", "Kittitian", "Nevisian"),
    "LCA": ("Saint Lucia", "St Lucia", "Saint Lucian"), "MAF": ("Saint Martin", "St Martin", "Saint-Martin"),
    "SPM": ("Saint Pierre and Miquelon", "Saint-Pierre-et-Miquelon"),
    "VCT": ("Saint Vincent and the Grenadines", "St Vincent and the Grenadines", "Saint Vincent", "Vincentian"),
    "SXM": ("Sint Maarten",), "SUR": ("Suriname", "Surinam", "Surinamese"),
    "TTO": ("Trinidad and Tobago", "Trinidad", "Tobago", "Trinidadian", "Tobagonian"),
    "TCA": ("Turks and Caicos Islands", "Turks and Caicos"),
    "VGB": ("British Virgin Islands", "Virgin Islands, British", "BVI"),
    "VIR": ("United States Virgin Islands", "US Virgin Islands", "U.S. Virgin Islands", "Virgin Islands, U.S.", "USVI"),
    "SGS": ("South Georgia and the South Sandwich Islands", "South Georgia"),
    "UMI": ("United States Minor Outlying Islands",), "GUM": ("Guam", "Guamanian"),
    "ASM": ("American Samoa", "American Samoan"), "MNP": ("Northern Mariana Islands", "Northern Marianas"),
    # Asia and the Middle East
    "AFG": ("Afghanistan", "Afghan"), "ARM": ("Armenia", "Armenian"), "AZE": ("Azerbaijan", "Azerbaijani", "Azeri"),
    "BTN": ("Bhutan", "Bhutanese"), "BRN": ("Brunei", "Brunei Darussalam", "Bruneian"), "KHM": ("Cambodia", "Cambodian"),
    "CYP": ("Cyprus", "Cypriot"), "GEO": ("Georgia", "Georgian", "Sakartvelo"), "ISR": ("Israel", "Israeli"),
    "KAZ": ("Kazakhstan", "Kazakh", "Kazakhstani"), "KGZ": ("Kyrgyzstan", "Kyrgyz Republic", "Kyrgyz", "Kyrgyzstani"),
    "LAO": ("Laos", "Lao People's Democratic Republic", "Lao PDR", "Lao", "Laotian"), "MDV": ("Maldives", "Maldivian"),
    "MNG": ("Mongolia", "Mongolian"), "PSE": ("Palestine", "State of Palestine", "Palestinian", "Palestinian Territories"),
    "TJK": ("Tajikistan", "Tajik", "Tajikistani"), "THA": ("Thailand", "Thai"), "TLS": ("Timor-Leste", "East Timor", "Timorese"),
    "TUR": ("Türkiye", "Turkiye", "Turkey", "Turkish"), "TKM": ("Turkmenistan", "Turkmen"), "UZB": ("Uzbekistan", "Uzbek", "Uzbekistani"),
    # Europe
    "ALA": ("Åland Islands", "Aland Islands", "Aland"), "ALB": ("Albania", "Albanian", "Shqipëria"), "AND": ("Andorra", "Andorran"),
    "AUT": ("Austria", "Austrian", "Österreich", "Osterreich"), "BLR": ("Belarus", "Belarusian", "Byelorussian"),
    "BEL": ("Belgium", "Belgian", "Belgique", "België", "Belgien"),
    "BIH": ("Bosnia and Herzegovina", "Bosnia", "Bosnian", "Herzegovinian"), "BGR": ("Bulgaria", "Bulgarian"),
    "HRV": ("Croatia", "Croatian", "Hrvatska"), "CZE": ("Czechia", "Czech Republic", "Czech"),
    "DNK": ("Denmark", "Danish", "Dane", "Danmark"), "EST": ("Estonia", "Estonian", "Eesti"),
    "FRO": ("Faroe Islands", "Faroes", "Faroese"), "FIN": ("Finland", "Finnish", "Suomi"), "GIB": ("Gibraltar", "Gibraltarian"),
    "GRC": ("Greece", "Greek", "Hellenic Republic", "Hellas"), "GGY": ("Guernsey",), "HUN": ("Hungary", "Hungarian", "Magyarország"),
    "ISL": ("Iceland", "Icelandic", "Icelander", "Ísland"), "IMN": ("Isle of Man", "Manx"), "JEY": ("Jersey",),
    "LVA": ("Latvia", "Latvian", "Latvija"), "LIE": ("Liechtenstein",), "LTU": ("Lithuania", "Lithuanian", "Lietuva"),
    "LUX": ("Luxembourg", "Luxembourgish", "Luxembourger"), "MLT": ("Malta", "Maltese"),
    "MDA": ("Moldova", "Republic of Moldova", "Moldovan"), "MCO": ("Monaco", "Monegasque"), "MNE": ("Montenegro", "Montenegrin"),
    "MKD": ("North Macedonia", "Macedonia", "Republic of North Macedonia", "Macedonian"),
    "NOR": ("Norway", "Norwegian", "Norge"), "POL": ("Poland", "Polish", "Polska"), "ROU": ("Romania", "Romanian", "România"),
    "SMR": ("San Marino", "Sammarinese"), "SRB": ("Serbia", "Serbian", "Srbija"), "SVK": ("Slovakia", "Slovak Republic", "Slovak"),
    "SVN": ("Slovenia", "Slovenian", "Slovene"), "SJM": ("Svalbard and Jan Mayen", "Svalbard"),
    "CHE": ("Switzerland", "Swiss", "Schweiz", "Suisse", "Svizzera"), "VAT": ("Holy See", "Vatican", "Vatican City"),
    "XKX": ("Kosovo", "RKS", "Kosovar", "Republic of Kosovo"),
    # Oceania
    "COK": ("Cook Islands", "Cook Islander"), "FJI": ("Fiji", "Fijian"), "PYF": ("French Polynesia", "Polynésie française"),
    "KIR": ("Kiribati", "I-Kiribati"), "MHL": ("Marshall Islands", "Marshallese"),
    "FSM": ("Micronesia", "Federated States of Micronesia", "Micronesian"), "NRU": ("Nauru", "Nauruan"),
    "NCL": ("New Caledonia", "Nouvelle-Calédonie"), "NIU": ("Niue", "Niuean"), "NFK": ("Norfolk Island",), "PLW": ("Palau", "Palauan"),
    "PNG": ("Papua New Guinea", "Papua New Guinean"), "PCN": ("Pitcairn", "Pitcairn Islands"), "WSM": ("Samoa", "Samoan"),
    "SLB": ("Solomon Islands", "Solomon Islander"), "TKL": ("Tokelau",), "TON": ("Tonga", "Tongan"), "TUV": ("Tuvalu", "Tuvaluan"),
    "VUT": ("Vanuatu", "Ni-Vanuatu"), "WLF": ("Wallis and Futuna",), "CXR": ("Christmas Island",),
    "CCK": ("Cocos (Keeling) Islands", "Cocos Islands", "Keeling Islands"),
    # No one lives there (UNINHABITED): known so a record naming them reads right, never a customer's country
    "ATA": ("Antarctica",), "BVT": ("Bouvet Island",), "HMD": ("Heard Island and McDonald Islands",),
    "ATF": ("French Southern Territories",), "IOT": ("British Indian Ocean Territory",),
})
# No permanent population: no names or addresses entry is needed for them (coverage()).
UNINHABITED = ("ATA", "BVT", "HMD", "SGS", "ATF", "IOT", "UMI")
# The formal names ISO 3166-1 gives (iso-codes data, checked 2026-12-02), as an ID or a
# record may print them: "REPUBLIC OF KENYA", "Korea, Republic of". Lower priority than COUNTRIES.
# Not ISO's: Taiwan's "Republic of China", which its passports print.
FORMAL = {
    "AFG": ('Islamic Republic of Afghanistan',), "AGO": ('Republic of Angola',), "ALB": ('Republic of Albania',),
    "AND": ('Principality of Andorra',), "ARG": ('Argentine Republic',), "ARM": ('Republic of Armenia',),
    "AUT": ('Republic of Austria',), "AZE": ('Republic of Azerbaijan',), "BDI": ('Republic of Burundi',),
    "BEL": ('Kingdom of Belgium',), "BEN": ('Republic of Benin',), "BGD": ("People's Republic of Bangladesh",),
    "BGR": ('Republic of Bulgaria',), "BHR": ('Kingdom of Bahrain',), "BHS": ('Commonwealth of the Bahamas',),
    "BIH": ('Republic of Bosnia and Herzegovina',), "BLR": ('Republic of Belarus',),
    "BOL": ('Plurinational State of Bolivia', 'Bolivia, Plurinational State of'),
    "BRA": ('Federative Republic of Brazil',), "BTN": ('Kingdom of Bhutan',), "BWA": ('Republic of Botswana',),
    "CHE": ('Swiss Confederation',), "CHL": ('Republic of Chile',), "CIV": ("Republic of Côte d'Ivoire",),
    "CMR": ('Republic of Cameroon',),
    "COD": ('Congo, The Democratic Republic of the', 'The Democratic Republic of the Congo'),
    "COL": ('Republic of Colombia',), "COM": ('Union of the Comoros',), "CPV": ('Republic of Cabo Verde',),
    "CRI": ('Republic of Costa Rica',), "CUB": ('Republic of Cuba',), "CYP": ('Republic of Cyprus',),
    "DEU": ('Federal Republic of Germany',), "DJI": ('Republic of Djibouti',), "DMA": ('Commonwealth of Dominica',),
    "DNK": ('Kingdom of Denmark',), "DZA": ("People's Democratic Republic of Algeria",), "ECU": ('Republic of Ecuador',),
    "EGY": ('Arab Republic of Egypt',), "ERI": ('the State of Eritrea',), "ESP": ('Kingdom of Spain',),
    "EST": ('Republic of Estonia',), "ETH": ('Federal Democratic Republic of Ethiopia',),
    "FIN": ('Republic of Finland',), "FJI": ('Republic of Fiji',), "FRA": ('French Republic',),
    "FSM": ('Micronesia, Federated States of',), "GAB": ('Gabonese Republic',),
    "GBR": ('United Kingdom of Great Britain and Northern Ireland',), "GHA": ('Republic of Ghana',),
    "GIN": ('Republic of Guinea',), "GMB": ('Republic of the Gambia',), "GNB": ('Republic of Guinea-Bissau',),
    "GNQ": ('Republic of Equatorial Guinea',), "GTM": ('Republic of Guatemala',), "GUY": ('Republic of Guyana',),
    "HKG": ('Hong Kong Special Administrative Region of China',), "HND": ('Republic of Honduras',),
    "HRV": ('Republic of Croatia',), "HTI": ('Republic of Haiti',), "IDN": ('Republic of Indonesia',),
    "IND": ('Republic of India',), "IRN": ('Iran, Islamic Republic of',), "IRQ": ('Republic of Iraq',),
    "ISL": ('Republic of Iceland',), "ISR": ('State of Israel',), "ITA": ('Italian Republic',),
    "JOR": ('Hashemite Kingdom of Jordan',), "KAZ": ('Republic of Kazakhstan',), "KEN": ('Republic of Kenya',),
    "KHM": ('Kingdom of Cambodia',), "KIR": ('Republic of Kiribati',),
    "KOR": ('Korea, Republic of', 'Republic of Korea'), "KWT": ('State of Kuwait',), "LBN": ('Lebanese Republic',),
    "LBR": ('Republic of Liberia',), "LIE": ('Principality of Liechtenstein',),
    "LKA": ('Democratic Socialist Republic of Sri Lanka',), "LSO": ('Kingdom of Lesotho',),
    "LTU": ('Republic of Lithuania',), "LUX": ('Grand Duchy of Luxembourg',), "LVA": ('Republic of Latvia',),
    "MAC": ('Macao Special Administrative Region of China',), "MAR": ('Kingdom of Morocco',),
    "MCO": ('Principality of Monaco',), "MDA": ('Moldova, Republic of',), "MDG": ('Republic of Madagascar',),
    "MDV": ('Republic of Maldives',), "MEX": ('United Mexican States',), "MHL": ('Republic of the Marshall Islands',),
    "MLI": ('Republic of Mali',), "MLT": ('Republic of Malta',), "MMR": ('Republic of Myanmar',),
    "MNP": ('Commonwealth of the Northern Mariana Islands',), "MOZ": ('Republic of Mozambique',),
    "MRT": ('Islamic Republic of Mauritania',), "MUS": ('Republic of Mauritius',), "MWI": ('Republic of Malawi',),
    "NAM": ('Republic of Namibia',), "NER": ('Republic of the Niger',), "NGA": ('Federal Republic of Nigeria',),
    "NIC": ('Republic of Nicaragua',), "NLD": ('Kingdom of the Netherlands',), "NOR": ('Kingdom of Norway',),
    "NPL": ('Federal Democratic Republic of Nepal',), "NRU": ('Republic of Nauru',), "OMN": ('Sultanate of Oman',),
    "PAK": ('Islamic Republic of Pakistan',), "PAN": ('Republic of Panama',), "PER": ('Republic of Peru',),
    "PHL": ('Republic of the Philippines',), "PLW": ('Republic of Palau',),
    "PNG": ('Independent State of Papua New Guinea',), "POL": ('Republic of Poland',),
    "PRK": ("Korea, Democratic People's Republic of",), "PRT": ('Portuguese Republic',),
    "PRY": ('Republic of Paraguay',), "PSE": ('the State of Palestine', 'Palestine, State of'),
    "QAT": ('State of Qatar',), "RWA": ('Rwandese Republic',), "SAU": ('Kingdom of Saudi Arabia',),
    "SDN": ('Republic of the Sudan',), "SEN": ('Republic of Senegal',), "SLE": ('Republic of Sierra Leone',),
    "SLV": ('Republic of El Salvador',), "SMR": ('Republic of San Marino',), "SOM": ('Federal Republic of Somalia',),
    "SRB": ('Republic of Serbia',), "SSD": ('Republic of South Sudan',),
    "STP": ('Democratic Republic of Sao Tome and Principe',), "SUR": ('Republic of Suriname',),
    "SVN": ('Republic of Slovenia',), "SWE": ('Kingdom of Sweden',), "SWZ": ('Kingdom of Eswatini',),
    "SYC": ('Republic of Seychelles',), "SYR": ('Syrian Arab Republic',), "TCD": ('Republic of Chad',),
    "TGO": ('Togolese Republic',), "THA": ('Kingdom of Thailand',), "TJK": ('Republic of Tajikistan',),
    "TLS": ('Democratic Republic of Timor-Leste',), "TON": ('Kingdom of Tonga',),
    "TTO": ('Republic of Trinidad and Tobago',), "TUN": ('Republic of Tunisia',), "TUR": ('Republic of Türkiye',),
    "TWN": ('Republic of China', 'Taiwan, Province of China'), "TZA": ('Tanzania, United Republic of',),
    "UGA": ('Republic of Uganda',), "URY": ('Eastern Republic of Uruguay',), "UZB": ('Republic of Uzbekistan',),
    "VEN": ('Bolivarian Republic of Venezuela', 'Venezuela, Bolivarian Republic of'),
    "VIR": ('Virgin Islands of the United States',), "VUT": ('Republic of Vanuatu',),
    "WSM": ('Independent State of Samoa',), "YEM": ('Republic of Yemen',), "ZAF": ('Republic of South Africa',),
    "ZMB": ('Republic of Zambia',), "ZWE": ('Republic of Zimbabwe',),
}
_ALIAS = {}
for _code, _names in list(COUNTRIES.items()) + list(FORMAL.items()):
    for _n in (_code,) + _names:
        _ALIAS.setdefault(re.sub(r"[^A-Z]", "", _n.upper()), _code)


def country(text):
    """The ISO alpha-3 code of a country or nationality as a document prints
    it ("United States (Nebraska)", "INDIAN", "GBR"); "" when unknown."""
    text = re.sub(r"\(.*?\)", "", text or "").strip()
    return _ALIAS.get(re.sub(r"[^A-Z]", "", text.upper()), "")


def country_name(code):
    return COUNTRIES.get(code, (code,))[0]


# ── an entry: its header and its body ────────────────────────────────────────

def _years(text):
    """"5, 10-10.75" -> [(5.0, 5.0), (10.0, 10.75)]."""
    out = []
    for part in (p.strip() for p in (text or "").split(",")):
        if not part:
            continue
        lo, _, hi = part.partition("-")
        lo, hi = float(lo), float(hi or lo)
        if not 0 <= lo <= hi <= 100:
            raise ValueError
        out.append((lo, hi))
    return out


def parse(text, entry_id=""):
    """An entry from its markdown: {id, title, kind, countries, documents,
    used_by, reader_note, number_format, number_note, number_check,
    valid_years, body, text}. ValueError says what is wrong, in words a QC
    lead can act on."""
    from fincrime.documents import id_scan          # the document types (id_scan imports this module)
    text = (text or "").replace("\r\n", "\n").strip()
    m = re.match(r"---\n(.*?)\n---\n?(.*)", text, re.S)
    if not m:
        raise ValueError("An entry starts with its header between two lines of three dashes (---): title, kind, countries.")
    head, body = {}, m.group(2).strip()
    for n, line in enumerate(m.group(1).splitlines(), 2):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, sep, value = line.partition(":")
        key = key.strip().lower()
        if not sep or key not in HEADER_KEYS:
            raise ValueError(f"Header line {n} ({line.strip()[:60]}): each line is one of {', '.join(HEADER_KEYS)}, then a colon.")
        head[key] = value.strip()
    title = head.get("title", "")
    if not title:
        raise ValueError("The header needs a title.")
    kind = head.get("kind", "")
    if kind not in dict(KINDS):
        raise ValueError(f"kind is one of {', '.join(k for k, _ in KINDS)} (it says {kind or 'nothing'}).")
    countries = [c.strip().upper() for c in head.get("countries", "").split(",") if c.strip()]
    if not countries:
        raise ValueError("countries: the ISO codes it covers (USA, IND …), or * for every country.")
    bad = [c for c in countries if c != "*" and c not in COUNTRIES]
    if bad:
        raise ValueError(f"countries: {', '.join(bad)} is not a three-letter country code this console knows.")
    documents = [d.strip() for d in head.get("document", "").split(",") if d.strip()]
    if kind == "document":
        if not documents:
            raise ValueError("A document entry names its document type: document: Passport (or National ID card …).")
        wrong = [d for d in documents if d not in id_scan.DOC_TYPES or d == "Not an identity document"]
        if wrong:
            raise ValueError(f"document: {', '.join(wrong)} is not a type the reader returns ({', '.join(id_scan.DOC_TYPES[:-1])}).")
    if kind == "company":
        from fincrime import kyb                   # the company documents the KYB reader returns
        wrong = [d for d in documents if d not in kyb.DOC_TYPES]
        if wrong:
            raise ValueError(f"document: {', '.join(wrong)} is not a company document the reader returns ({', '.join(kyb.DOC_TYPES)}).")
    owner_threshold = None
    if head.get("owner_threshold"):
        try:
            owner_threshold = float(head["owner_threshold"])
        except ValueError:
            owner_threshold = -1
        if not 0 <= owner_threshold <= 100 or kind != "company":
            raise ValueError("owner_threshold is for a company entry: the share (0 to 100, in %) over which an owner is identified.")
        owner_threshold = int(owner_threshold) if owner_threshold == int(owner_threshold) else owner_threshold
    new_company_months = None
    if head.get("new_company_months"):
        try:
            new_company_months = int(head["new_company_months"])
        except ValueError:
            new_company_months = -1
        if not 0 <= new_company_months <= 60 or kind != "company":
            raise ValueError("new_company_months is for a company entry: a company incorporated fewer months ago than this "
                             "gets a note for the analyst, 0 to 60 (0: no note).")
    used_by =[u.strip() for u in head.get("used_by", "").split(",") if u.strip()]
    if not used_by or [u for u in used_by if u not in dict(USES)]:
        raise ValueError(f"used_by: one or more of {', '.join(k for k, _ in USES)}.")
    number_format = head.get("number_format", "")
    if number_format:
        try:
            re.compile(number_format)
        except re.error as exc:
            raise ValueError(f"number_format is not a valid pattern ({exc}).") from None
    if head.get("number_check") and head["number_check"] not in CHECKS:
        raise ValueError(f"number_check: {', '.join(CHECKS)}, or leave it out.")
    try:
        valid_years = _years(head.get("valid_years", ""))
    except ValueError:
        raise ValueError("valid_years: years from issue to expiry, as numbers or ranges (5, 10-10.75).") from None
    if (number_format or valid_years or head.get("number_check")) and "checks" not in used_by:
        raise ValueError("The entry gives rules (number_format, number_check, valid_years): add checks to used_by.")
    if len(body) < MIN_BODY:
        raise ValueError("Write the knowledge itself below the header: a few lines at least.")
    fields = [x.strip() for x in head.get("fields", "").split(",") if x.strip()]
    rejects_on = None                               # not said: Settings' general rule decides
    if "rejects_on" in head:
        from fincrime import auto_reject           # the findings that can reject
        rejects_on = [x.strip() for x in head["rejects_on"].split(",") if x.strip()]
        rejects_on = [] if rejects_on == ["none"] else rejects_on
        bad = [x for x in rejects_on if x not in auto_reject.REJECTABLE]
        if bad:
            raise ValueError(f"rejects_on: {', '.join(bad)} is not a finding that can reject ({', '.join(auto_reject.REJECTABLE)}, "
                             "or none).")
        if kind != "document":
            raise ValueError("rejects_on is for a document entry: what rejects that document by itself.")
    compares = [x.strip() for x in head.get("compares", "").split(",") if x.strip()]
    if compares:
        from fincrime import across                 # what can be compared across applications
        bad = [x for x in compares if x not in across.COMPARES]
        if bad:
            raise ValueError(f"compares: {', '.join(bad)} is not something compared across applications ({', '.join(across.COMPARES)}).")
        if kind != "fraud":
            raise ValueError("compares is for a fraud entry: what every new ID is compared on with the other applications.")
        if "checks" not in used_by:
            raise ValueError("The entry compares applications (compares): add checks to used_by.")
    date_order = " ".join(head.get("date_order", "").lower().split())
    if date_order:
        from fincrime.documents import postprocess  # the orders post-processing knows
        if date_order not in postprocess.ORDERS or kind != "document":
            raise ValueError("date_order is for a document entry: day first (03/04/1991 is 3 April) or month first (4 March), "
                             "how the document prints a date in numbers.")
    fraud_findings = None                           # not said: the console's list (auto_reject.FRAUD)
    if "fraud_findings" in head:
        from fincrime import auto_reject           # the findings that can reject
        fraud_findings = [x.strip() for x in head["fraud_findings"].split(",") if x.strip()]
        fraud_findings = [] if fraud_findings == ["none"] else fraud_findings
        allowed = auto_reject.REJECTABLE + ("didit",)
        bad = [x for x in fraud_findings if x not in allowed]
        if bad:
            raise ValueError(f"fraud_findings: {bad[0]} is not a finding that rejects ({', '.join(allowed)}, or none).")
        if kind != "fraud":
            raise ValueError("fraud_findings is for a fraud entry: the findings whose rejection tells the customer no reason.")
    min_number = None
    if head.get("min_number"):
        try:
            min_number = int(head["min_number"])
        except ValueError:
            min_number = -1
        if not 1 <= min_number <= 20 or kind != "fraud":     # it applies while the entry compares (a line of compares)
            raise ValueError("min_number is for a fraud entry that compares applications: the shortest document number worth "
                             "comparing, 1 to 20 characters.")
    bad_status = None
    if "bad_status" in head:
        bad_status = [" ".join(x.lower().split()) for x in head["bad_status"].split(",") if x.strip()]
        if kind != "company" or not bad_status:
            raise ValueError("bad_status is for a company entry: the words of a company status that cannot be onboarded "
                             "(dissolved, liquidation …), comma-separated.")
    father_in_name = None
    if "father_in_name" in head:
        father_in_name = _yes(head["father_in_name"], "father_in_name")
        if kind != "names":
            raise ValueError("father_in_name is for a names entry: yes when the father's name an ID prints is part of the "
                             "person's name (compared with the listed name as part of it).")
    mask_number = None
    if "mask_number" in head:
        mask_number = _yes(head["mask_number"], "mask_number")
        if kind != "document":
            raise ValueError("mask_number is for a document entry: yes when only the number's last four digits may be kept.")
    accepted_documents = None
    if "accepted_documents" in head:
        from fincrime.documents import id_scan as _ids     # the types the reader returns
        accepted_documents = [x.strip() for x in head["accepted_documents"].split(",") if x.strip()]
        wrong = [x for x in accepted_documents if x not in _ids.DOC_TYPES or x == "Not an identity document"]
        if wrong or not accepted_documents:
            raise ValueError(f"accepted_documents: {', '.join(wrong) or 'nothing'} is not a type the reader returns "
                             f"({', '.join(_ids.DOC_TYPES[:-1])}).")
        if kind != "rules":
            raise ValueError("accepted_documents is for a rules entry: the identity documents accepted.")
    register_screenshot = None
    if "register_screenshot" in head:
        register_screenshot = _yes(head["register_screenshot"], "register_screenshot")
        if kind != "company":
            raise ValueError("register_screenshot is for a company entry: yes when a company register search is kept only "
                             "with a screenshot of the register's page.")
    if kind == "messages":
        from fincrime import customer_words        # the headings and the words the console fills in
        customer_words.validate(body)
    rules = _rules(head, kind)
    return {**rules, "father_in_name": father_in_name, "register_screenshot": register_screenshot, "mask_number": mask_number,
            "accepted_documents": accepted_documents, "date_order": date_order, "fraud_findings": fraud_findings, "min_number": min_number, "bad_status": bad_status, "id": entry_id, "title": title, "kind": kind, "countries": countries, "documents": documents, "used_by": used_by,
            "reader_note": head.get("reader_note", ""), "fields": fields, "rejects_on": rejects_on,
            "photo_tips": head.get("photo_tips", ""), "compares": compares, "owner_threshold": owner_threshold,
            "new_company_months": new_company_months,
            "number_format": number_format, "number_note": head.get("number_note", ""),
            "number_check": head.get("number_check", ""), "valid_years": valid_years, "body": body, "text": text}


# The client's process after the checks (fincrime/escalation, fincrime/poa): what is escalated and to whom, how
# long each step may take, the share of closed cases QC reviews, and what a proof of address must be.
PROCESS_KEYS = ("fraud_action", "edd_on", "us_person_check", "pep_approver", "sla_hours", "sla_edd_days", "qc_closed_pct",
                "poa_required", "poa_max_months", "restricted_countries",
                # who does each step, and the choices its form offers (fincrime/escalation)
                "escalation_pic", "edd_pic", "skopenow_by", "qc_by", "payout_by", "fraud_typologies", "typology_of",
                "skopenow_compare", "qc_errors")
_ROLE_WORDS = {"escalation_pic": "the levels that decide an escalation (a suspected fake ID, a restricted country)",
               "edd_pic": "the levels that decide an EDD case", "skopenow_by": "the levels that record a SKOPENOW report",
               "qc_by": "the levels that review the QC sample",
               "payout_by": "the levels that decide a payout whose name is not the verified customer's"}
_LIST_WORDS = {"fraud_typologies": "the fraud typologies the escalation PIC chooses from",
               "skopenow_compare": "what a SKOPENOW report is compared on before a match is cleared",
               "qc_errors": "what a QC error can be"}
FRAUD_ACTIONS = ("escalate", "reject then review", "reject")
EDD_ON = ("Possible match", "True match")
LEVELS = ("L1", "L2", "EDD", "QC")
_NUMBERS = {"sla_hours": (1, 720, "sla_hours: the hours to confirm and screen a case, 1 to 720."),
            "sla_edd_days": (1, 90, "sla_edd_days: the days an EDD escalation may take, 1 to 90."),
            "qc_closed_pct": (0, 100, "qc_closed_pct: the share of closed cases the QC lead reviews, 0 to 100 (%)."),
            "poa_max_months": (1, 36, "poa_max_months: how old a proof of address may be, 1 to 36 months.")}


def _process_lists(head, out):
    for key, what in _ROLE_WORDS.items():
        if key in head:
            out[key] = [x.strip().upper() for x in head[key].split(",") if x.strip()]
            if not out[key] or [x for x in out[key] if x not in LEVELS]:
                raise ValueError(f"{key}: {what} ({', '.join(LEVELS)}), comma-separated.")
    for key, what in _LIST_WORDS.items():
        if key in head:
            out[key] = [" ".join(x.split()) for x in head[key].split(",") if x.strip()]
            if not out[key]:
                raise ValueError(f"{key}: {what}, comma-separated.")
    if "typology_of" in head:
        from fincrime import escalation             # the findings a fake ID is escalated on
        out["typology_of"] = {}
        for part in [p.strip() for p in head["typology_of"].split(";") if p.strip()]:
            finding, _, typ = (x.strip() for x in part.partition("="))
            if finding not in escalation.FINDINGS or not typ:
                raise ValueError(f"typology_of: finding = typology pairs separated by ';', a finding one of "
                                 f"{', '.join(escalation.FINDINGS)} ({part!r} is not).")
            out["typology_of"][finding] = " ".join(typ.split())
        listed = out.get("fraud_typologies") or [" ".join(x.split()) for x in (head.get("fraud_typologies") or "").split(",") if x.strip()]
        bad = sorted({t for t in out["typology_of"].values() if t not in listed})
        if bad:
            raise ValueError(f"typology_of: {bad[0]} is not in fraud_typologies.")


def _process_rules(head, out):
    _process_lists(head, out)
    if "fraud_action" in head:
        out["fraud_action"] = " ".join(head["fraud_action"].split()).lower()
        if out["fraud_action"] not in FRAUD_ACTIONS:
            raise ValueError("fraud_action: escalate (a fake ID goes to the escalation PIC first), reject then review (the console "
                             "rejects it, the PIC reviews the rejection after) or reject (the console rejects it by itself).")
    if "edd_on" in head:
        given = [x.strip() for x in head["edd_on"].split(",") if x.strip()]
        out["edd_on"] = [o for o in EDD_ON if o.lower() in {x.lower() for x in given}]
        if len(out["edd_on"]) != len(given):
            raise ValueError(f"edd_on: the hit outcomes that go to EDD rather than closing ({', '.join(EDD_ON)}).")
    if "pep_approver" in head:
        out["pep_approver"] = head["pep_approver"].strip().upper()
        if out["pep_approver"] not in LEVELS:
            raise ValueError(f"pep_approver: the level that approves a PEP after EDD ({', '.join(LEVELS)}).")
    for k, (lo, hi, why) in _NUMBERS.items():
        if k in head:
            try:
                out[k] = int(head[k])
            except ValueError:
                out[k] = lo - 1
            if not lo <= out[k] <= hi:
                raise ValueError(why)
    if "restricted_countries" in head:
        out["restricted_countries"] = [x.strip().upper() for x in head["restricted_countries"].split(",") if x.strip()]
        bad = [x for x in out["restricted_countries"] if x not in COUNTRIES]
        if bad:
            raise ValueError(f"restricted_countries: {', '.join(bad)} is not a three-letter country code this console knows.")


# How a watchlist hit is decided (fincrime/hit_rules): the reasons that clear a hit alone (strong) and those needed in
# twos (weak), how far apart two years of birth must be, the words that are not a name (legal forms, particles), the
# reasons that need a source or a person, and when an application may be rejected as inconclusive.
HIT_KEYS = ("strong_reasons", "weak_reasons", "weak_needed", "year_gap_min", "legal_forms", "name_particles", "needs_source",
            "person_only", "inconclusive_min_hits", "inconclusive_countries", "inconclusive_unless_id_from", "inconclusive_by",
            # the risk a decided hit carries: a cleared one, and an escalated one (high on these, else the other level)
            "hit_risk_cleared", "hit_risk_high", "hit_risk_other")
RISK_LEVELS = ("Low", "Medium", "High")
# The sanctioned and prohibited places (fincrime/places): countries by code, regions by the words an address prints.
PLACE_KEYS = ("sanctioned_countries", "prohibited_countries", "sanctioned_regions", "prohibited_regions")
_HIT_NUMBERS = {"weak_needed": (1, 5, "weak_needed: how many weak reasons together clear a hit, 1 to 5."),
                "year_gap_min": (1, 20, "year_gap_min: how many years a year of birth must be from the listed year or range "
                                        "to count, 1 to 20."),
                "inconclusive_min_hits": (1, 500, "inconclusive_min_hits: the fewest hits an alert has before it may be "
                                                  "rejected as inconclusive, 1 to 500.")}


def _words(value):
    return [" ".join(x.lower().split()) for x in value.split(",") if x.strip()]


def _codes_of(head, key):
    codes = [x.strip().upper() for x in head[key].split(",") if x.strip()]
    bad = [x for x in codes if x not in COUNTRIES]
    if bad:
        raise ValueError(f"{key}: {', '.join(bad)} is not a three-letter country code this console knows.")
    return codes


def _hit_rules(head, out):
    if not any(k in head for k in HIT_KEYS):
        return
    from fincrime import hit_rules                  # the reasons a hit can be decided on
    for key in ("strong_reasons", "weak_reasons", "needs_source", "person_only"):
        if key in head:
            out[key] = [x.strip().lower() for x in head[key].split(",") if x.strip()]
            bad = [x for x in out[key] if x not in hit_rules.FACTORS]
            if bad:
                raise ValueError(f"{key}: {', '.join(bad)} is not a reason a hit is decided on ({', '.join(hit_rules.FACTORS)}).")
    both = set(out.get("strong_reasons") or []) & set(out.get("weak_reasons") or [])
    if both:
        raise ValueError(f"{sorted(both)[0]} is both a strong and a weak reason: put it in one of the two.")
    for k, (lo, hi, why) in _HIT_NUMBERS.items():
        if k in head:
            try:
                out[k] = int(head[k])
            except ValueError:
                out[k] = lo - 1
            if not lo <= out[k] <= hi:
                raise ValueError(why)
    for key in ("legal_forms", "name_particles"):
        if key in head:
            out[key] = _words(head[key])
    for key in ("inconclusive_countries", "inconclusive_unless_id_from"):
        if key in head:
            out[key] = _codes_of(head, key)
    if "inconclusive_by" in head:
        out["inconclusive_by"] = [x.strip().upper() for x in head["inconclusive_by"].split(",") if x.strip()]
        if not out["inconclusive_by"] or [x for x in out["inconclusive_by"] if x not in LEVELS]:
            raise ValueError(f"inconclusive_by: the levels that may reject an application as inconclusive ({', '.join(LEVELS)}).")
    for key in ("hit_risk_cleared", "hit_risk_other"):
        if key in head:
            out[key] = head[key].strip().capitalize()
            if out[key] not in RISK_LEVELS:
                raise ValueError(f"{key}: {', '.join(RISK_LEVELS[:-1])} or {RISK_LEVELS[-1]}.")
    if "hit_risk_high" in head:
        out["hit_risk_high"] = [x.strip().lower() for x in head["hit_risk_high"].split(",") if x.strip()]
        bad = [x for x in out["hit_risk_high"] if x not in hit_rules.RISK_HIGH_ON]
        if not out["hit_risk_high"] or bad:
            raise ValueError("hit_risk_high: what makes an escalated hit high risk, of " + ", ".join(hit_rules.RISK_HIGH_ON)
                             + (f" ({bad[0]} is not)." if bad else "."))


def _place_rules(head, out):
    for key in ("sanctioned_countries", "prohibited_countries"):
        if key in head:
            out[key] = _codes_of(head, key)
    for key in ("sanctioned_regions", "prohibited_regions"):
        if key in head:
            out[key] = _words(head[key])
            if not out[key]:
                raise ValueError(f"{key}: the regions, as an address prints them, comma-separated.")


def _yes(value, key):
    v = (value or "").strip().lower()
    if v not in ("yes", "no"):
        raise ValueError(f"{key}: yes or no.")
    return v == "yes"


def _rules(head, kind):
    """A rules entry's decision rules (fincrime/decision_rules), each None
    when the entry does not say."""
    from fincrime import decision_rules
    keys = ("close_no_hit", "clear_confidence", "clear_needs_dob_differs", "always_person", "risk_high", "risk_medium",
            "high_risk_countries") + tuple(decision_rules.CATEGORY_WORDS_KEYS) + PROCESS_KEYS + HIT_KEYS + PLACE_KEYS
    out = {k: None for k in keys}
    given = [k for k in keys if k in head]
    if given and kind != "rules":
        raise ValueError(f"{given[0]} is for a rules entry (kind: rules): the client's decision rules.")
    if not given:
        return out
    for k in ("close_no_hit", "clear_needs_dob_differs", "us_person_check", "poa_required"):
        if k in head:
            out[k] = _yes(head[k], k)
    _process_rules(head, out)
    _hit_rules(head, out)
    _place_rules(head, out)
    if "clear_confidence" in head:
        try:
            out["clear_confidence"] = int(head["clear_confidence"])
        except ValueError:
            out["clear_confidence"] = -1
        if not 50 <= out["clear_confidence"] <= 100:
            raise ValueError("clear_confidence: how sure the AI must be to clear a hit, 50 to 100 (%).")
    if "always_person" in head:
        out["always_person"] = [x.strip() for x in head["always_person"].split(",") if x.strip()]
    for k in ("risk_high", "risk_medium"):
        if k in head:
            out[k] = [x.strip() for x in head[k].split(",") if x.strip()]
            bad = [x for x in out[k] if x not in decision_rules.FACTORS]
            if bad:
                raise ValueError(f"{k}: {', '.join(bad)} is not a risk factor ({', '.join(decision_rules.FACTORS)}).")
    if "high_risk_countries" in head:
        out["high_risk_countries"] = [x.strip().upper() for x in head["high_risk_countries"].split(",") if x.strip()]
        bad = [x for x in out["high_risk_countries"] if x not in COUNTRIES]
        if bad:
            raise ValueError(f"high_risk_countries: {', '.join(bad)} is not a three-letter country code this console knows.")
    for k in decision_rules.CATEGORY_WORDS_KEYS:
        if k in head:
            out[k] = [" ".join(x.lower().split()) for x in head[k].split(",") if x.strip()]
            if not out[k]:
                raise ValueError(f"{k}: the words in a watchlist record's category that mean it, comma-separated.")
    return out


def template(kind="document"):
    """A new entry's starting text."""
    if kind == "document":
        return ("---\ntitle: \nkind: document\ncountries: \ndocument: Passport\nused_by: reader, decision, checks\n"
                "reader_note: \nfields: \ndate_order: \nnumber_format: \nnumber_note: \nvalid_years: \n"
                "rejects_on: expired, mrz_differs, image_signs\nphoto_tips: \n---\n"
                "## How to recognise it\n- \n\n## What it prints\n- \n\n## Rules\n- \n\n## Signs of a fake\n- \n")
    if kind == "rules":
        return ("---\ntitle: \nkind: rules\ncountries: *\nused_by: checks\nclose_no_hit: yes\nclear_confidence: 90\n"
                "clear_needs_dob_differs: yes\nalways_person: Sanctions, PEP\n---\n## When a case closes without a person\n- \n")
    if kind == "messages":
        from fincrime import customer_words
        return customer_words.template()
    if kind == "company":
        return ("---\ntitle: \nkind: company\ncountries: \ndocument: Company register extract\nused_by: reader, checks\n"
                "reader_note: \nnumber_format: \nnumber_note: \nowner_threshold: 25\n---\n"
                "## How to recognise it\n- \n\n## What it prints\n- \n\n## Rules\n- \n")
    return (f"---\ntitle: \nkind: {kind}\ncountries: \nused_by: decision\n---\n## What to know\n- \n")


# ── the state: every entry's versions ────────────────────────────────────────

STATE = {"entries": {}, "history": {}, "saves": [], "version": "C1", "loaded": False}


def _files():
    return {p.stem: p.read_text(encoding="utf-8") for p in sorted(DIR.glob("*.md"))}


def load(stored=()):
    """The entries from the files, with the versions saved in the console
    (StateStore records of KIND) on top. A saved version that no longer
    parses is skipped (the one before it stays in force)."""
    history = {}
    for eid, text in _files().items():
        history[eid] = [dict(parse(text, eid), n=1, by="", at="", note="", source="file")]
    saves = sorted((r for r in stored or () if r.get("entry") and r.get("text")), key=lambda r: (r.get("seq", 0), r.get("at", "")))
    for r in saves:
        try:
            entry = parse(r["text"], r["entry"])
        except ValueError:
            continue
        history.setdefault(r["entry"], []).append(dict(entry, n=int(r.get("n") or len(history.get(r["entry"], [])) + 1),
                                                       by=r.get("by", ""), at=r.get("at", ""), note=r.get("note", ""),
                                                       source="console"))
    STATE.update(entries={eid: versions[-1] for eid, versions in history.items()}, history=history,
                 saves=list(reversed(saves)), version=f"C{1 + len(saves)}", loaded=True)
    return STATE


def _state():
    """The state, loaded from the files on first use when the app has not
    loaded it with the saved versions yet."""
    if not STATE["loaded"]:
        load()
    return STATE


def version():
    return _state()["version"]


def saves():
    """The versions saved in the console, newest first."""
    return list(_state()["saves"])


def get(entry_id):
    return _state()["entries"].get(entry_id)


def history(entry_id):
    return list(reversed(_state()["history"].get(entry_id, [])))


def entries(kind=None):
    order = [k for k, _ in KINDS]
    out = [e for e in _state()["entries"].values() if kind is None or e["kind"] == kind]
    return sorted(out, key=lambda e: (order.index(e["kind"]), e["countries"] != ["*"], e["title"].lower()))


def new_version(entry_id, text, note, actor, at, is_new=False):
    """The record of a new version of `entry_id` (a new entry when `is_new`),
    to store under KIND. ValueError when the id, the text or the note will
    not do."""
    entry_id = (entry_id or "").strip().lower()
    if not ID_RE.fullmatch(entry_id) or len(entry_id) > 60:
        raise ValueError("The entry's name is lower-case letters, digits and dashes, such as passport-sgp.")
    current = get(entry_id)
    if is_new and current:
        raise ValueError(f"There is already an entry {entry_id}: open it and save a new version instead.")
    if not is_new and not current:
        raise ValueError(f"There is no entry {entry_id}.")
    entry = parse(text, entry_id)
    if current and entry["text"] == current["text"]:
        raise ValueError("Nothing changed: the text is the version in force.")
    note = (note or "").strip()
    if not note:
        raise ValueError("Say what you changed and why: the note is kept with the version, so the next person knows.")
    n = (current["n"] + 1) if current else 1
    return {"id": f"{entry_id}@{n}", "entry": entry_id, "n": n, "text": entry["text"], "note": note[:400], "by": actor, "at": at,
            "seq": len(_state()["saves"]) + 1}


# ── what the AI is given, and what a case matched ────────────────────────────

def _covers(entry, codes):
    return "*" in entry["countries"] or any(c in entry["countries"] for c in codes if c)


def document_entries(document_type, issuing_country):
    """The document entries for this type and country, the country's own
    first; every-country entries (any passport) after it."""
    code = country(issuing_country)
    found = [e for e in entries("document") if document_type in e["documents"] and _covers(e, [code])]
    return sorted(found, key=lambda e: e["countries"] == ["*"])


def matched(read):
    """The entries that bear on this read: its document's, then the names and
    addresses of the country that issued it and of the holder's nationality,
    then the analysts' lessons (every country's, and the country's own).
    [] for no read or something that is not an identity document."""
    if not read or read.get("document_type") in (None, "", "Not an identity document"):
        return []
    f = read.get("fields") or {}
    codes = [country(read.get("issuing_country")), country(f.get("nationality"))]
    out = document_entries(read.get("document_type"), read.get("issuing_country"))
    for kind in ("names", "addresses"):
        out += [e for e in entries(kind) if e["countries"] != ["*"] and _covers(e, codes)]
    out += [e for e in entries("lessons") if _covers(e, codes)]
    return out


def for_person(who):
    """matched() for a screening's person (id_screening.person), with the
    rules entries the AI deciding a hit reads (how a hit is decided, the
    sanctioned and prohibited places): the person's countries' own, and the
    every-country ones."""
    who = who or {}
    found = matched({"document_type": who.get("document_type"), "issuing_country": who.get("issuing_country"),
                     "fields": {"nationality": who.get("nationality")}})
    if not found:
        return found
    codes = [country(who.get("issuing_country")), country(who.get("nationality"))]
    return found + [e for e in entries("rules") if "decision" in e["used_by"] and _covers(e, codes)]


def rules_entry(read):
    """The entry whose rules the checks hold this document to: the country's
    own entry for its type (an every-country entry gives no number rules)."""
    for e in matched(read):
        if e["kind"] == "document" and "checks" in e["used_by"] and e["countries"] != ["*"]:
            return e
    return None


def decision_entry(read):
    """The entry that speaks for this document's own decisions (what rejects
    it, the tips for a new photo): its country's entry for the type, else an
    every-country entry for the type (any passport); None when there is none."""
    if not read or read.get("document_type") in (None, "", "Not an identity document"):
        return None
    found = document_entries(read.get("document_type"), read.get("issuing_country"))
    return found[0] if found else None


def cite(entry):
    """What a decision keeps of the entry it was made under."""
    return {"entry": entry["id"], "title": entry["title"], "version": version(), "n": entry.get("n", 1)} if entry else None


def for_ai(body):
    """An entry's text as an AI is given it: without its Source line, which is
    for the people who review the entry."""
    return re.sub(r"^Source:.*\n(?:[ \t]*\n)?", "", body or "", flags=re.M)


def reader_block():
    """What the AI reading an ID is given beside its instructions: a line per
    document it knows, and the fraud entries."""
    lines = []
    for e in entries():
        if "reader" not in e["used_by"] or e["kind"] == "company":     # company documents: the KYB reader's (fincrime/kyb)
            continue
        if e["reader_note"]:
            learned = learned_lines(e["body"])         # the analysts' lessons on reading it (fincrime/lessons)
            lines.append(f"- {e['title']}: {e['reader_note']}" + (f" Prints: {', '.join(e['fields'])}." if e.get("fields") else "")
                         + (f" Dates in numbers: {e['date_order']}." if e.get("date_order") else "")
                         + (" Learned from cases: " + " ".join(x[2:] for x in learned) if learned else ""))
        else:
            lines.append(f"- {e['title']}:\n" + "\n".join("  " + x for x in for_ai(e["body"])[:3000].splitlines() if x.strip()))
    if not lines:
        return ""
    return (f"\n\n## What the team knows (context layer {version()})\nUse it to read and review the document: the formats each "
            "type prints and what is normal for it. It never replaces what is printed: transcribe what you see. A list of what "
            "a document prints is where to start, not the whole list: put anything else it prints in extra_fields.\n"
            + "\n".join(lines))


def learned_lines(body, section="Learned from cases"):
    """The "- " lines of an entry's lessons section (none: [])."""
    lines, inside = [], False
    for line in (body or "").splitlines():
        if re.match(r"##\s", line.strip()):
            inside = line.strip()[2:].strip().lower() == section.lower()
        elif inside and line.strip().startswith("- ") and not re.match(r"-\s*None( logged)? yet", line.strip(), re.I):
            lines.append(line.strip())
    return lines


def decision_block(found):
    """The entries a hit's decision is given, whole (their ## headings one
    level under the entry's title)."""
    use = [e for e in found if "decision" in e["used_by"]]
    if not use:
        return ""
    return (f"\n\n## Context for this customer (context layer {version()})\nWhat the team knows about this customer's document, "
            "names and addresses. Use it to judge whether a difference between the customer and the record is a convention "
            "(a name order, a transliteration, a renamed place) or a different person.\n\n"
            + "\n\n".join(f"### {e['title']}\n" + re.sub(r"^##(?=\s)", "####", for_ai(e["body"]), flags=re.M) for e in use))


def stamp(found):
    """What a case keeps of the context it was read or decided under."""
    return {"version": version(), "entries": [e["id"] for e in found]}


def titles(ids):
    return [(i, (get(i) or {}).get("title", i)) for i in ids or []]


# ── the rules the checks hold a document to ──────────────────────────────────

_VERHOEFF_D = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
               [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
               [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
               [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
_VERHOEFF_P = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
               [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
               [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8]]


def verhoeff_ok(digits):
    """The Verhoeff check (Aadhaar's last digit): True when the number's own
    check digit is right."""
    c = 0
    for i, d in enumerate(reversed([int(x) for x in digits])):
        c = _VERHOEFF_D[c][_VERHOEFF_P[i % 8][d]]
    return c == 0


def dvla_ok(number, born):
    """Does a UK driver number carry this date of birth? Characters 6 to 11
    are the decade digit, the month (plus 50 for a woman), the day and the
    year digit (DVLA). None when the number is too short to say."""
    digits = number[5:11]
    if len(number) < 11:
        return None
    if not digits.isdigit():
        return False
    month = int(digits[1:3])
    return (int(digits[0]) == born.year // 10 % 10 and (month if month <= 12 else month - 50) == born.month
            and int(digits[3:5]) == born.day and int(digits[5]) == born.year % 10)


def a(title):
    """The title with its article: an Indian passport, a United States passport."""
    return ("an " if title[:1].upper() in "AEIO" else "a ") + title


def _fits(span, ranges, slack_days=3):
    return any(lo - slack_days / 365.25 <= span <= hi + slack_days / 365.25 for lo, hi in ranges)


def _years_text(ranges):
    words = [f"{lo:g}" if lo == hi else f"{lo:g} to {hi:g}" for lo, hi in ranges]
    return (", ".join(words[:-1]) + " or " + words[-1]) if len(words) > 1 else words[0]


def document_findings(read, parse_date):
    """(entry, [findings], [passed]) for the document under its entry's
    rules; (None, [], []) when the context layer has no rules for it.
    `parse_date` turns a read's date into a date (id_scan._iso)."""
    entry = rules_entry(read)
    if not entry:
        return None, [], []
    f = read.get("fields") or {}
    found, passed = [], []
    number = re.sub(r"[\s-]", "", f.get("document_number") or "").upper()
    if entry["number_format"] and number:
        if re.fullmatch(entry["number_format"], number):
            passed.append("number format")
            if entry["number_check"] == "verhoeff" and number.isdigit():
                if verhoeff_ok(number):
                    passed.append("check digit")
                else:
                    found.append(f"The number {f.get('document_number')} fails its check digit (Verhoeff)")
            born = parse_date(f.get("date_of_birth"))
            if entry["number_check"] == "dvla" and born:
                ok = dvla_ok(number, born)
                if ok:
                    passed.append("date of birth in the number")
                elif ok is False:
                    found.append(f"The driver number {f.get('document_number')} does not carry the date of birth {born.isoformat()}: "
                                 "its characters 6 to 11 are the holder's (decade, month, plus 50 for a woman, day, year)")
        else:
            found.append(f"The number {f.get('document_number')} is not in {a(entry['title'])}'s format"
                         + (f": {entry['number_note']}" if entry["number_note"] else ""))
    issued, expires = parse_date(f.get("date_of_issue")), parse_date(f.get("date_of_expiry"))
    if entry["valid_years"] and issued and expires:
        span = (expires - issued).days / 365.25
        if _fits(span, entry["valid_years"]):
            passed.append("validity period")
        else:
            found.append(f"Issued {issued.isoformat()} and expiring {expires.isoformat()} ({span:.1f} years): {a(entry['title'])} runs "
                         f"{_years_text(entry['valid_years'])} years")
    return entry, found, passed


# ── what the knowledge did: on one case, and across the cases ────────────────

CONTEXT_CHECK = "Context layer rules"                  # id_scan.CONTEXT_CHECK (id_scan imports this module)


def _requests(case):
    return [r for r in [case.get("photo_request")] + [p.get("request") for p in case.get("photos") or []] if r]


def case_use(case):
    """What the context layer did on one case: [{id, title, kind, uses}],
    each use a short line (reading the ID, the checks, the rejection, the
    tips for a new photo, deciding hits), the document's entry first; and
    the versions the case was read and decided under."""
    read = case.get("read") or {}
    uses, order = {}, []

    def use(eid, what):
        if not get(eid):
            return
        if eid not in uses:
            uses[eid] = []
            order.append(eid)
        if what not in uses[eid]:
            uses[eid].append(what)
    rc = read.get("context") or {}
    for eid in rc.get("entries") or []:
        if (get(eid) or {}).get("kind") == "document":
            use(eid, "reading the ID: what it prints and the formats it uses")
    row = next((c for c in case.get("checks") or [] if c.get("label") == CONTEXT_CHECK), None)
    rules = rules_entry(read) if read else None
    if row and rules and row.get("state") != "na":
        use(rules["id"], "the checks: " + ("flagged it, " + row["detail"][:160] if row["state"] in ("warn", "fail")
                                         else "the number and validity fit its rules"))
    rj = case.get("rejection") or {}
    if (rj.get("context") or {}).get("entry"):
        use(rj["context"]["entry"], "rejecting the ID: " + "; ".join(r["label"].lower() for r in rj.get("reasons") or []))
    elif rc and case.get("status") != "closed":     # an open case read under the context layer: what would still reject it
        from fincrime import auto_reject
        entry = decision_entry(read)
        if entry and entry.get("rejects_on") is not None:
            use(entry["id"], "what would reject it: " + (", ".join(auto_reject.SHORT[k] for k in entry["rejects_on"]) or "nothing")
                + " (none found)")
    for req in _requests(case):
        if (req.get("context") or {}).get("entry"):
            use(req["context"]["entry"], "the tips in the request for a new photo")
    ac = case.get("across") or {}
    if (ac.get("context") or {}).get("entry"):
        other = [m for m in ac.get("matches") or [] if not m.get("same_person")]
        again = [m for m in ac.get("matches") or [] if m.get("same_person")]
        use(ac["context"]["entry"], ("comparing it with " + str(ac.get("compared", 0)) + " other application"
                                     + ("s" if ac.get("compared") != 1 else "") + ": "
                                     + ("its document number is on " + ", ".join(m["case"] for m in other) + ", in another name: flagged"
                                        if other else "no other person's application has its document number")
                                     + ("; the same person applied before (" + ", ".join(m["case"] for m in again) + ")" if again else "")))
    cl = case.get("closed") or {}
    if cl.get("auto") and (cl.get("rules") or {}).get("entry"):
        from fincrime import decision_rules
        use(cl["rules"]["entry"], "closing it without a person: " + (decision_rules.closing_words(get(cl["rules"]["entry"])) or "its rules"))
    if rc:
        from fincrime import decision_rules
        rated = decision_rules.risk(case)
        if rated:
            use(rated["entry"]["entry"], f"rating the risk: {rated['level']}"
                + (" (" + "; ".join(label for _, label in rated["because"]) + ")" if rated["because"] else ", no risk factor found"))
    for later in case.get("across_later") or []:
        if (later.get("context") or {}).get("entry"):
            use(later["context"]["entry"], f"a later application, {later['case']}, has the same document number"
                + (": the same person, applying again" if later.get("same_person") else f", in another name ({later.get('name')}): flagged"))
    if rc:                                          # the fraud entries go to every reader since the context layer came in
        for e in entries("fraud"):
            if "reader" in e["used_by"]:
                use(e["id"], "reading the ID: the signs of a fake to look for")
    hits = [h for h in (case.get("screening") or {}).get("hits") or [] if ((h.get("ai") or {}).get("context") or {}).get("entries")]
    counts = {}
    for h in hits:
        for eid in h["ai"]["context"]["entries"]:
            counts[eid] = counts.get(eid, 0) + 1
    for eid, n in counts.items():
        use(eid, f"deciding {n} watchlist hit{'s' if n != 1 else ''}")
    rows = [{"id": eid, "title": get(eid)["title"], "kind": get(eid)["kind"], "uses": uses[eid]} for eid in order]
    versions = sorted({v for v in [rc.get("version")] + [((h.get("ai") or {}).get("context") or {}).get("version") for h in hits]
                       + [(rj.get("context") or {}).get("version")] if v})
    versions = sorted(set(versions) | {v for v in [((case.get("across") or {}).get("context") or {}).get("version")] if v})
    return {"rows": rows, "versions": versions, "general_reject": bool(rj and (rj.get("context") or {}).get("settings")),
            "before": bool(read) and not rc}


def impact(scans, businesses=()):
    """What the knowledge decided across the cases: per entry, how many
    cases it was read with, flagged by its rules, rejected under it, asked
    a new photo with its tips, and watchlist hits decided with it; with the
    totals the page leads with."""
    per = {}

    def add(eid, key):
        if get(eid):
            per.setdefault(eid, {"read": 0, "flagged": 0, "rejected": 0, "photo": 0, "hits": 0})[key] += 1
    reads = rejected = rejected_ctx = hits = hits_ctx = covered = before = 0
    for s in scans:
        read = s.get("read") or {}
        if read and read.get("document_type") not in (None, "", "Not an identity document") and not read.get("context"):
            before += 1                             # read before the context layer came in: not a gap in it
        elif read and read.get("document_type") not in (None, "", "Not an identity document"):
            reads += 1
            docs = [e for e in (read.get("context") or {}).get("entries") or [] if (get(e) or {}).get("kind") == "document"]
            covered += bool(docs)
            for eid in docs:
                add(eid, "read")
            row = next((c for c in s.get("checks") or [] if c.get("label") == CONTEXT_CHECK), None)
            rules = rules_entry(read)
            if row and rules and row.get("state") in ("warn", "fail"):
                add(rules["id"], "flagged")
        ac = s.get("across") or {}
        if ac.get("flagged") and (ac.get("context") or {}).get("entry"):
            add(ac["context"]["entry"], "flagged")
        rj = s.get("rejection") or {}
        if rj:
            rejected += 1
            if (rj.get("context") or {}).get("entry"):
                rejected_ctx += 1
                add(rj["context"]["entry"], "rejected")
        for req in _requests(s):
            if (req.get("context") or {}).get("entry"):
                add(req["context"]["entry"], "photo")
        for h in (s.get("screening") or {}).get("hits") or []:
            ai = h.get("ai") or {}
            if ai.get("status") != "done":
                continue
            hits += 1
            if (ai.get("context") or {}).get("version"):
                hits_ctx += 1
                for eid in ai["context"].get("entries") or []:
                    add(eid, "hits")
    for b in businesses:                            # a business's register extract, read under a company entry (fincrime/kyb)
        for eid in ((b.get("read") or {}).get("context") or {}).get("entries") or []:
            add(eid, "read")
            if any(c["label"] == "Company number" and c["state"] in ("warn", "fail") for c in b.get("checks") or []):
                add(eid, "flagged")
    rows = sorted(({"id": eid, "title": get(eid)["title"], "kind": get(eid)["kind"], **n, "total": sum(n.values())}
                   for eid, n in per.items()), key=lambda r: (-r["total"], r["title"]))
    return {"rows": rows, "reads": reads, "covered": covered, "before": before, "rejected": rejected, "rejected_ctx": rejected_ctx,
            "hits": hits, "hits_ctx": hits_ctx}


# ── how the knowledge connects: the ontology ─────────────────────────────────
# What the page draws of the entries' headers, nothing new: each kind of
# knowledge, what it holds, what ties it to a case (the document type and the
# country the ID gives), and the decisions it feeds; then one country at a
# time, its entries and the gaps.

STEPS = (("read", "Reading the ID"), ("checks", "The checks"), ("reject", "Rejecting by itself"),
         ("photo", "Asking for a new photo"), ("across", "Comparing applications"), ("hits", "Deciding watchlist hits"),
         ("owners", "Identifying a business's owners"), ("closing", "Closing a case without a person"),
         ("risk", "Rating the risk"))
STEP_CLASS = {"read": "blue", "checks": "violet", "reject": "rose", "photo": "amber", "across": "orange", "hits": "emerald",
              "owners": "primary", "closing": "slate", "risk": "rose"}
HOLDS = {"document": "what the document prints and its formats; its number's format and check digit; how long it runs; "
                     "what rejects it; what to tell a customer whose photo of it could not be used",
         "names": "how the names of a country's people are ordered, spelt and transliterated",
         "addresses": "how a country writes an address; places renamed or merged",
         "fraud": "the signs of a fake; what every new ID is compared on with the other applications",
         "lessons": "the analysts' corrections of the AI, approved by the QC lead",
         "company": "what a country's company register extract prints; its company number's format; over what share an owner "
                    "is identified",
         "rules": "the client's decision rules: when a case closes without a person, when a hit may be cleared, which lists always "
                  "go to a person, how risky a customer is",
         "messages": "what customers are told, in the client's words: a photo that could not be used, a file that is not an ID, "
                     "a rejection"}
TIED_BY = {"document": "the document type the AI reads, and the country that issued it",
           "names": "the country that issued the ID, and the holder's nationality",
           "addresses": "the country that issued the ID, and the holder's nationality",
           "fraud": "every ID, whatever its country",
           "lessons": "every watchlist hit, or a country's own customers",
           "company": "the country of the business's registry (a KYB case)",
           "rules": "every case, a country's own rules first",
           "messages": "every customer, a country's own entry first (its customers' language)"}


def feeds(entry):
    """The decisions an entry feeds (STEPS keys), from its header."""
    out = []
    if "reader" in entry["used_by"]:
        out.append("read")
    if ("checks" in entry["used_by"] and (entry["countries"] != ["*"] or entry["kind"] == "company")
            and (entry.get("number_format") or entry.get("number_check") or entry.get("valid_years") or entry.get("bad_status"))):
        out.append("checks")
    if entry.get("rejects_on") or entry.get("fraud_findings") is not None or entry["kind"] == "messages":
        out.append("reject")
    if entry.get("photo_tips") or entry["kind"] == "messages":
        out.append("photo")
    if entry.get("compares"):
        out.append("across")
    if "decision" in entry["used_by"]:
        out.append("hits")
    if entry.get("owner_threshold") is not None:
        out.append("owners")
    if any(entry.get(k) is not None for k in ("close_no_hit", "clear_confidence", "clear_needs_dob_differs", "always_person")):
        out.append("closing")
    if entry.get("risk_high") is not None or entry.get("risk_medium") is not None:
        out.append("risk")
    return out


def _facts(entry):
    """A few words on what the entry gives each decision it feeds."""
    from fincrime import auto_reject
    out = []
    rules = [w for w, on in (("number format", entry.get("number_format")),
                             ("check digit" if entry.get("number_check") == "verhoeff" else "date of birth in the number",
                              entry.get("number_check")),
                             ("validity", entry.get("valid_years"))) if on]
    if rules and "checks" in feeds(entry):
        out.append("rules: " + ", ".join(rules))
    if entry.get("date_order"):
        out.append(f"dates {entry['date_order']}")
    if entry.get("rejects_on"):
        out.append("rejects on: " + ", ".join(auto_reject.SHORT[k] for k in entry["rejects_on"]))
    elif entry["kind"] == "document" and entry.get("rejects_on") == []:
        out.append("rejects on nothing by itself")
    if entry.get("compares"):
        out.append("compares: the document number" + (f" ({entry['min_number']} characters or more)" if entry.get("min_number") else ""))
    if entry.get("fraud_findings"):
        out.append("the customer is told no reason for: " + ", ".join(auto_reject.SHORT.get(k, "Didit's decline") for k in entry["fraud_findings"]))
    if entry.get("bad_status"):
        out.append("cannot be onboarded: " + ", ".join(entry["bad_status"]))
    if entry["kind"] == "messages":
        out.append("the words to the customer: a new photo, a rejection")
    if entry.get("owner_threshold") is not None:
        out.append(f"owners over {entry['owner_threshold']}% are identified")
    if entry.get("new_company_months"):
        out.append(f"a company under {entry['new_company_months']} months old gets a note")
    if entry.get("clear_confidence") is not None:
        out.append(f"a hit cleared at {entry['clear_confidence']}% or more"
                   + (", the date of birth differing" if entry.get("clear_needs_dob_differs") else ""))
    if entry.get("always_person"):
        out.append("always a person: " + ", ".join(entry["always_person"]))
    if entry.get("risk_high"):
        out.append(f"{len(entry['risk_high'])} high and {len(entry.get('risk_medium') or [])} medium risk factors")
    words = [f"{k.replace('_words', '').replace('_', ' ')}: {', '.join(entry[k])}" for k in ("sanctions_words", "pep_words", "adverse_media_words")
             if entry.get(k)]
    if words:
        out.append("a record's category means " + "; ".join(words))
    return out


def _node(entry):
    return {"id": entry["id"], "title": entry["title"], "kind": entry["kind"], "documents": entry.get("documents") or [],
            "feeds": feeds(entry), "facts": _facts(entry), "n": entry.get("n", 1)}


def ontology():
    """The entries as one connected model: {"steps", "kinds": [{kind,
    label, n, holds, tied_by, feeds}], "countries": [{code, name,
    documents, names, addresses, lessons, gaps}], "every": the entries every
    country's IDs get}. Each node is {id, title, kind, documents, feeds,
    facts}."""
    kinds = []
    for kind, label in KINDS:
        found = entries(kind)
        if found:
            kinds.append({"kind": kind, "label": label, "n": len(found), "holds": HOLDS[kind], "tied_by": TIED_BY[kind],
                          "feeds": [k for k, _ in STEPS if any(k in feeds(e) for e in found)]})
    every = [_node(e) for e in entries() if e["countries"] == ["*"] and e["kind"] != "company"]
    countries = []
    for row in coverage()["documents"]:
        code = row["code"]
        own = lambda kind: [_node(e) for e in entries(kind) if code in e["countries"]]          # noqa: E731
        docs, names, addresses = own("document"), own("names"), own("addresses")
        gaps = [f"{n['title']}: no tip for a new photo" for n in docs if "photo" not in n["feeds"]]
        if not names:
            gaps.append("no names entry: its customers' hits are decided without its naming conventions")
        if not addresses:
            gaps.append("no addresses entry: its customers' hits are decided without its address conventions")
        countries.append({"code": code, "name": row["name"], "documents": docs, "names": names, "addresses": addresses,
                          "lessons": own("lessons"), "companies": own("company"), "gaps": gaps})
    return {"steps": STEPS, "step_class": STEP_CLASS, "kinds": kinds, "countries": countries, "every": every}


# ── the page and the export ──────────────────────────────────────────────────

def coverage():
    """What the context layer covers: {"documents": rows for the countries
    with a document entry of their own ({code, name, documents [(type,
    entry)], names, addresses}), "groups": the other countries, grouped by
    their names entry ({names, addresses: [entries], countries: [names]}),
    "general": the every-country document entries they read under,
    "names_countries" and "addresses_countries": how many countries those
    entries cover, "covered": how many have both, "known": how many
    countries the console knows, "missing": the inhabited countries short of
    either, "uninhabited": the names of the places no one lives}."""
    rows, named, placed = {}, {}, {}
    for e in entries():
        for code in e["countries"]:
            if code == "*":
                continue
            if e["kind"] == "names":
                named.setdefault(code, e)
            if e["kind"] == "addresses":
                placed.setdefault(code, e)
            row = rows.setdefault(code, {"code": code, "name": country_name(code), "documents": [], "names": None, "addresses": None})
            if e["kind"] == "document":
                row["documents"] += [(d, e) for d in e["documents"]]
            elif e["kind"] in ("names", "addresses") and not row[e["kind"]]:
                row[e["kind"]] = e
    full = sorted((r for r in rows.values() if r["documents"]), key=lambda r: (-len(r["documents"]), r["name"]))
    groups = {}
    for r in rows.values():
        if not r["documents"] and r["names"]:
            g = groups.setdefault(r["names"]["id"], {"names": r["names"], "addresses": [], "countries": []})
            g["countries"].append(r["name"])
            if r["addresses"] and r["addresses"] not in g["addresses"]:
                g["addresses"].append(r["addresses"])
    for g in groups.values():
        g["countries"].sort()
    inhabited = [c for c in COUNTRIES if c not in UNINHABITED]
    return {"documents": full, "groups": sorted(groups.values(), key=lambda g: -len(g["countries"])),
            "general": [e for e in entries("document") if e["countries"] == ["*"]],
            "names_countries": len(named), "addresses_countries": len(placed),
            "covered": sum(1 for c in inhabited if c in named and c in placed), "known": len(COUNTRIES),
            "missing": sorted(country_name(c) for c in inhabited if c not in named or c not in placed),
            "uninhabited": [country_name(c) for c in UNINHABITED]}


def merge_same(rows):
    """The rows of "What the AI knew" (case_use's or kyb.knew's) with the
    same kind and the same uses as one row naming every entry, in the order
    each first appears: {id (the first entry's), entries [{id, title}], kind,
    uses}. Two entries that did the same thing read once."""
    out, seen = [], {}
    for r in rows or []:
        key = (r.get("kind"), tuple(r.get("uses") or []))
        if key in seen:
            seen[key]["entries"].append({"id": r["id"], "title": r["title"]})
            continue
        seen[key] = dict(r, entries=[{"id": r["id"], "title": r["title"]}])
        out.append(seen[key])
    return out


def export():
    """Every entry in force, as one markdown file."""
    parts = [f"# Context layer {version()}\n\nExported {date.today().isoformat()}: {len(_state()['entries'])} entries. "
             "Each entry's header (between the --- lines) says what it covers and who uses it."]
    for e in entries():
        parts.append(f"<!-- entry: {e['id']}, version {e['n']} -->\n{e['text']}")
    return "\n\n".join(parts) + "\n"


def _inline(text):
    html = str(escape(text))
    html = re.sub(r"`([^`]+)`", r"<code>\1</code>", html)
    html = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", html)
    return html


def to_html(body):
    """The markdown the entries use (## headings, - and 1. lists, | tables,
    **bold**, `code`, paragraphs) as HTML; everything else is text."""
    out, lines, i = [], (body or "").splitlines(), 0
    while i < len(lines):
        line = lines[i].rstrip()
        if not line.strip():
            i += 1
            continue
        h = re.match(r"(#{2,4})\s+(.*)", line)
        if h:
            level = min(len(h.group(1)) + 2, 6)
            out.append(f"<h{level}>{_inline(h.group(2))}</h{level}>")
            i += 1
        elif line.lstrip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            head, *rest = rows or [[]]
            out.append('<table class="tbl ctx-tbl"><thead><tr>' + "".join(f"<th>{_inline(c)}</th>" for c in head) + "</tr></thead><tbody>"
                       + "".join("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>" for r in rest) + "</tbody></table>")
        elif re.match(r"\s*(?:[-*]|\d+\.)\s+", line):
            ordered = bool(re.match(r"\s*\d+\.", line))
            items = []
            while i < len(lines) and re.match(r"\s*(?:[-*]|\d+\.)\s+", lines[i]):
                items.append(re.sub(r"^\s*(?:[-*]|\d+\.)\s+", "", lines[i]))
                i += 1
                while i < len(lines) and lines[i].startswith("  ") and lines[i].strip() and not re.match(r"\s*(?:[-*]|\d+\.)\s+", lines[i]):
                    items[-1] += " " + lines[i].strip()
                    i += 1
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}>" + "".join(f"<li>{_inline(x)}</li>" for x in items) + f"</{tag}>")
        else:
            para = []
            while i < len(lines) and lines[i].strip() and not re.match(r"(#{2,4})\s|\s*\||\s*(?:[-*]|\d+\.)\s+", lines[i]):
                para.append(lines[i].strip())
                i += 1
            out.append(f"<p>{_inline(' '.join(para))}</p>")
    return Markup("\n".join(out))
