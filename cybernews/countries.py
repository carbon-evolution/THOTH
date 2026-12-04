"""Country names and dashboard regions for every country a source can belong to (ISO-3166 alpha-2, plus EU and INT).

Regions follow the registry: APAC, Europe, Americas, Middle East (incl. Central Asia and the Caucasus),
Africa, and Global for international sources. Generated once from web/countries.json; edit by hand afterwards."""

REGIONS = {
    # regional bodies (private-use ISO codes): APCERT, AfricaCERT, CSIRTAmericas, OIC-CERT/GCC
    "XP": "APAC", "XA": "Africa", "XL": "Americas", "XM": "Middle East",
    "AD": "Europe", "AE": "Middle East", "AF": "APAC", "AG": "Americas", "AL": "Europe", "AM": "Middle East",
    "AO": "Africa", "AR": "Americas", "AT": "Europe", "AU": "APAC", "AZ": "Middle East", "BA": "Europe",
    "BB": "Americas", "BD": "APAC", "BE": "Europe", "BF": "Africa", "BG": "Europe", "BH": "Middle East",
    "BI": "Africa", "BJ": "Africa", "BN": "APAC", "BO": "Americas", "BR": "Americas", "BS": "Americas",
    "BT": "APAC", "BW": "Africa", "BY": "Europe", "BZ": "Americas", "CA": "Americas", "CD": "Africa",
    "CF": "Africa", "CG": "Africa", "CH": "Europe", "CI": "Africa", "CL": "Americas", "CM": "Africa",
    "CN": "APAC", "CO": "Americas", "CR": "Americas", "CU": "Americas", "CV": "Africa", "CY": "Europe",
    "CZ": "Europe", "DE": "Europe", "DJ": "Africa", "DK": "Europe", "DM": "Americas", "DO": "Americas",
    "DZ": "Africa", "EC": "Americas", "EE": "Europe", "EG": "Africa", "EH": "Africa", "ER": "Africa",
    "ES": "Europe", "ET": "Africa", "EU": "Europe", "FI": "Europe", "FJ": "APAC", "FK": "Americas",
    "FM": "APAC", "FR": "Europe", "GA": "Africa", "GB": "Europe", "GD": "Americas", "GE": "Middle East",
    "GH": "Africa", "GL": "Europe", "GM": "Africa", "GN": "Africa", "GQ": "Africa", "GR": "Europe",
    "GT": "Americas", "GW": "Africa", "GY": "Americas", "HK": "APAC", "HN": "Americas", "HR": "Europe",
    "HT": "Americas", "HU": "Europe", "ID": "APAC", "IE": "Europe", "IL": "Middle East", "IN": "APAC",
    "INT": "Global", "IQ": "Middle East", "IR": "Middle East", "IS": "Europe", "IT": "Europe", "JM": "Americas",
    "JO": "Middle East", "JP": "APAC", "KE": "Africa", "KG": "Middle East", "KH": "APAC", "KI": "APAC",
    "KM": "Africa", "KN": "Americas", "KP": "APAC", "KR": "APAC", "KW": "Middle East", "KZ": "Middle East",
    "LA": "APAC", "LB": "Middle East", "LC": "Americas", "LI": "Europe", "LK": "APAC", "LR": "Africa",
    "LS": "Africa", "LT": "Europe", "LU": "Europe", "LV": "Europe", "LY": "Africa", "MA": "Africa",
    "MC": "Europe", "MD": "Europe", "ME": "Europe", "MG": "Africa", "MH": "APAC", "MK": "Europe",
    "ML": "Africa", "MM": "APAC", "MN": "APAC", "MO": "APAC", "MR": "Africa", "MT": "Europe",
    "MU": "Africa", "MV": "APAC", "MW": "Africa", "MX": "Americas", "MY": "APAC", "MZ": "Africa",
    "NA": "Africa", "NC": "APAC", "NE": "Africa", "NG": "Africa", "NI": "Americas", "NL": "Europe",
    "NO": "Europe", "NP": "APAC", "NR": "APAC", "NZ": "APAC", "OM": "Middle East", "PA": "Americas",
    "PE": "Americas", "PG": "APAC", "PH": "APAC", "PK": "APAC", "PL": "Europe", "PR": "Americas",
    "PS": "Middle East", "PT": "Europe", "PW": "APAC", "PY": "Americas", "QA": "Middle East", "RO": "Europe",
    "RS": "Europe", "RU": "Europe", "RW": "Africa", "SA": "Middle East", "SB": "APAC", "SC": "Africa",
    "SD": "Africa", "SE": "Europe", "SG": "APAC", "SI": "Europe", "SK": "Europe", "SL": "Africa",
    "SM": "Europe", "SN": "Africa", "SO": "Africa", "SR": "Americas", "SS": "Africa", "ST": "Africa",
    "SV": "Americas", "SY": "Middle East", "SZ": "Africa", "TD": "Africa", "TG": "Africa", "TH": "APAC",
    "TJ": "Middle East", "TL": "APAC", "TM": "Middle East", "TN": "Africa", "TO": "APAC", "TR": "Middle East",
    "TT": "Americas", "TV": "APAC", "TW": "APAC", "TZ": "Africa", "UA": "Europe", "UG": "Africa",
    "US": "Americas", "UY": "Americas", "UZ": "Middle East", "VC": "Americas", "VE": "Americas", "VN": "APAC",
    "VU": "APAC", "WS": "APAC", "XK": "Europe", "YE": "Middle East", "ZA": "Africa", "ZM": "Africa",
    "ZW": "Africa",
}

COUNTRY_NAMES = {
    "XP": "Asia-Pacific (regional)", "XA": "Africa (regional)", "XL": "Americas (regional)", "XM": "Middle East (regional)",
    "AD": "Andorra", "AE": "United Arab Emirates", "AF": "Afghanistan", "AG": "Antigua and Barbuda",
    "AL": "Albania", "AM": "Armenia", "AO": "Angola", "AR": "Argentina",
    "AT": "Austria", "AU": "Australia", "AZ": "Azerbaijan", "BA": "Bosnia and Herzegovina",
    "BB": "Barbados", "BD": "Bangladesh", "BE": "Belgium", "BF": "Burkina Faso",
    "BG": "Bulgaria", "BH": "Bahrain", "BI": "Burundi", "BJ": "Benin",
    "BN": "Brunei", "BO": "Bolivia", "BR": "Brazil", "BS": "Bahamas",
    "BT": "Bhutan", "BW": "Botswana", "BY": "Belarus", "BZ": "Belize",
    "CA": "Canada", "CD": "DR Congo", "CF": "Central African Republic", "CG": "Congo",
    "CH": "Switzerland", "CI": "Côte d'Ivoire", "CL": "Chile", "CM": "Cameroon",
    "CN": "China", "CO": "Colombia", "CR": "Costa Rica", "CU": "Cuba",
    "CV": "Cabo Verde", "CY": "Cyprus", "CZ": "Czech Republic", "DE": "Germany",
    "DJ": "Djibouti", "DK": "Denmark", "DM": "Dominica", "DO": "Dominican Republic",
    "DZ": "Algeria", "EC": "Ecuador", "EE": "Estonia", "EG": "Egypt",
    "EH": "W. Sahara", "ER": "Eritrea", "ES": "Spain", "ET": "Ethiopia",
    "EU": "European Union", "FI": "Finland", "FJ": "Fiji", "FK": "Falkland Islands",
    "FM": "Micronesia", "FR": "France", "GA": "Gabon", "GB": "United Kingdom",
    "GD": "Grenada", "GE": "Georgia", "GH": "Ghana", "GL": "Greenland",
    "GM": "Gambia", "GN": "Guinea", "GQ": "Eq. Guinea", "GR": "Greece",
    "GT": "Guatemala", "GW": "Guinea-Bissau", "GY": "Guyana", "HK": "Hong Kong",
    "HN": "Honduras", "HR": "Croatia", "HT": "Haiti", "HU": "Hungary",
    "ID": "Indonesia", "IE": "Ireland", "IL": "Israel", "IN": "India",
    "INT": "International", "IQ": "Iraq", "IR": "Iran", "IS": "Iceland",
    "IT": "Italy", "JM": "Jamaica", "JO": "Jordan", "JP": "Japan",
    "KE": "Kenya", "KG": "Kyrgyzstan", "KH": "Cambodia", "KI": "Kiribati",
    "KM": "Comoros", "KN": "Saint Kitts and Nevis", "KP": "North Korea", "KR": "South Korea",
    "KW": "Kuwait", "KZ": "Kazakhstan", "LA": "Laos", "LB": "Lebanon",
    "LC": "Saint Lucia", "LI": "Liechtenstein", "LK": "Sri Lanka", "LR": "Liberia",
    "LS": "Lesotho", "LT": "Lithuania", "LU": "Luxembourg", "LV": "Latvia",
    "LY": "Libya", "MA": "Morocco", "MC": "Monaco", "MD": "Moldova",
    "ME": "Montenegro", "MG": "Madagascar", "MH": "Marshall Islands", "MK": "North Macedonia",
    "ML": "Mali", "MM": "Myanmar", "MN": "Mongolia", "MO": "Macau",
    "MR": "Mauritania", "MT": "Malta", "MU": "Mauritius", "MV": "Maldives",
    "MW": "Malawi", "MX": "Mexico", "MY": "Malaysia", "MZ": "Mozambique",
    "NA": "Namibia", "NC": "New Caledonia", "NE": "Niger", "NG": "Nigeria",
    "NI": "Nicaragua", "NL": "Netherlands", "NO": "Norway", "NP": "Nepal",
    "NR": "Nauru", "NZ": "New Zealand", "OM": "Oman", "PA": "Panama",
    "PE": "Peru", "PG": "Papua New Guinea", "PH": "Philippines", "PK": "Pakistan",
    "PL": "Poland", "PR": "Puerto Rico", "PS": "Palestine", "PT": "Portugal",
    "PW": "Palau", "PY": "Paraguay", "QA": "Qatar", "RO": "Romania",
    "RS": "Serbia", "RU": "Russia", "RW": "Rwanda", "SA": "Saudi Arabia",
    "SB": "Solomon Islands", "SC": "Seychelles", "SD": "Sudan", "SE": "Sweden",
    "SG": "Singapore", "SI": "Slovenia", "SK": "Slovakia", "SL": "Sierra Leone",
    "SM": "San Marino", "SN": "Senegal", "SO": "Somalia", "SR": "Suriname",
    "SS": "S. Sudan", "ST": "São Tomé and Príncipe", "SV": "El Salvador", "SY": "Syria",
    "SZ": "Eswatini", "TD": "Chad", "TG": "Togo", "TH": "Thailand",
    "TJ": "Tajikistan", "TL": "Timor-Leste", "TM": "Turkmenistan", "TN": "Tunisia",
    "TO": "Tonga", "TR": "Türkiye", "TT": "Trinidad and Tobago", "TV": "Tuvalu",
    "TW": "Taiwan", "TZ": "Tanzania", "UA": "Ukraine", "UG": "Uganda",
    "US": "United States", "UY": "Uruguay", "UZ": "Uzbekistan", "VC": "Saint Vincent and the Grenadines",
    "VE": "Venezuela", "VN": "Vietnam", "VU": "Vanuatu", "WS": "Samoa",
    "XK": "Kosovo", "YE": "Yemen", "ZA": "South Africa", "ZM": "Zambia",
    "ZW": "Zimbabwe",
}

# Subregions (the user's Middle East scheme, 2026-12-06): finer groupings used to filter a set of countries together.
# A country keeps its dashboard region above; North Africa spans Africa and the Middle East (MENA).
SUBREGIONS = {
    "Gulf (GCC)": ("SA", "AE", "QA", "KW", "BH", "OM"),
    "Arabian Peninsula": ("YE",),
    "Levant": ("IL", "PS", "JO", "LB", "SY"),
    "Mesopotamia": ("IQ",),
    "Anatolia": ("TR",),
    "West Asia": ("IR",),
    "North Africa (MENA)": ("EG", "LY", "TN", "DZ", "MA", "SD"),
    "Caucasus": ("AM", "AZ", "GE"),
    "Central Asia": ("KZ", "KG", "TJ", "TM", "UZ"),
}
SUBREGION_OF = {c: name for name, codes in SUBREGIONS.items() for c in codes}

# Countries under broad US/EU sanctions programmes: companies based there need sanctions screening before any
# business use of THOTH's reporting. A watchlist entry can override this with `sanctions = true/false`.
SANCTIONS_SCREENING = frozenset({"IR", "KP", "SY", "CU", "RU", "BY"})

# Political blocs (membership overlaps, unlike SUBREGIONS). Watchlist entries get `political_regions` from their
# home country; the dashboard filters a bloc as its list of member countries.
POLITICAL_REGIONS = {
    "GCC": ("SA", "AE", "QA", "KW", "BH", "OM"),
    "Arab League": ("DZ", "BH", "KM", "DJ", "EG", "IQ", "JO", "KW", "LB", "LY", "MR", "MA", "OM", "PS", "QA", "SA",
                    "SO", "SD", "SY", "TN", "AE", "YE"),
    "ASEAN": ("BN", "KH", "ID", "LA", "MY", "MM", "PH", "SG", "TH", "VN", "TL"),
    "EU": ("AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU",
           "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE"),
    "NATO": ("AL", "BE", "BG", "CA", "HR", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IS", "IT", "LV", "LT", "LU",
             "ME", "NL", "MK", "NO", "PL", "PT", "RO", "SK", "SI", "ES", "SE", "TR", "GB", "US"),
    "Five Eyes": ("US", "GB", "CA", "AU", "NZ"),
    "Quad": ("US", "JP", "IN", "AU"),
}


def political_regions_of(country: str) -> list[str]:
    return [name for name, codes in POLITICAL_REGIONS.items() if country in codes]
