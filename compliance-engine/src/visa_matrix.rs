use crate::models::{VisaRequirementResponse, VisaResolveRequest};

pub const SCHENGEN_CODES: &[&str] = &[
    "AT", "BE", "BG", "HR", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IS", "IT", "LV",
    "LI", "LT", "LU", "MT", "NL", "NO", "PL", "PT", "RO", "SK", "SI", "ES", "SE", "CH",
];

pub fn is_schengen_code(code: &str) -> bool {
    let upper = code.to_uppercase();
    SCHENGEN_CODES.iter().any(|&c| c == upper)
}

fn rank(req_type: &str) -> u8 {
    match req_type {
        "visa-free" => 0,
        "visa-on-arrival" => 1,
        "e-voa" => 2,
        "e-visa" => 3,
        "visa-required" => 4,
        _ => 5,
    }
}

struct RuleEntry {
    req_type: &'static str,
    stay_limit_days: i64,
    notes: &'static str,
    estimated_cost: f64,
    portal_url: Option<&'static str>,
}

fn lookup_rule(citizenship: &str, destination: &str) -> RuleEntry {
    let c = citizenship.to_uppercase();
    let d = destination.to_uppercase();

    if c == d {
        return RuleEntry {
            req_type: "visa-free",
            stay_limit_days: 365,
            notes: "Home country — unrestricted entry and stay.",
            estimated_cost: 0.0,
            portal_url: None,
        };
    }

    // EU/Schengen citizens traveling within Schengen
    if is_schengen_code(&c) && is_schengen_code(&d) {
        return RuleEntry {
            req_type: "visa-free",
            stay_limit_days: 365,
            notes: "Freedom of movement within EU/EEA/Schengen.",
            estimated_cost: 0.0,
            portal_url: None,
        };
    }

    // Strong passports entering Schengen (US, GB, CA, AU, NZ, JP, SG, KR)
    let schengen_visa_free_citizens = ["US", "GB", "CA", "AU", "NZ", "JP", "SG", "KR", "BR", "MX"];
    if schengen_visa_free_citizens.contains(&c.as_str()) && is_schengen_code(&d) {
        return RuleEntry {
            req_type: "visa-free",
            stay_limit_days: 90,
            notes: "Schengen 90/180 rolling window rule applies (ETIAS authorization recommended).",
            estimated_cost: 0.0,
            portal_url: Some("https://travel-europe.europa.eu/etias_en"),
        };
    }

    match (c.as_str(), d.as_str()) {
        // US Citizens
        ("US", "TH") => RuleEntry {
            req_type: "visa-free",
            stay_limit_days: 60,
            notes: "60-day visa exemption for US citizens; extendable by 30 days in-country.",
            estimated_cost: 0.0,
            portal_url: Some("https://www.thaievisa.go.th/"),
        },
        ("US", "VN") => RuleEntry {
            req_type: "e-visa",
            stay_limit_days: 90,
            notes: "Apply online at least 3 business days before arrival (single or multiple entry).",
            estimated_cost: 25.0,
            portal_url: Some("https://evisa.xuatnhapcanh.gov.vn/"),
        },
        ("US", "CN") => RuleEntry {
            req_type: "visa-required",
            stay_limit_days: 60,
            notes: "Requires L-visa via embassy/consulate (or 240-hour transit without visa).",
            estimated_cost: 185.0,
            portal_url: Some("https://www.visaforchina.cn/"),
        },
        ("US", "TR") => RuleEntry {
            req_type: "visa-free",
            stay_limit_days: 90,
            notes: "90 days within any 180-day period for US passport holders.",
            estimated_cost: 0.0,
            portal_url: Some("https://www.evisa.gov.tr/"),
        },
        ("US", "GE") => RuleEntry {
            req_type: "visa-free",
            stay_limit_days: 365,
            notes: "1 year visa-free stay for US citizens.",
            estimated_cost: 0.0,
            portal_url: Some("https://www.evisa.gov.ge/"),
        },
        ("US", "MY") => RuleEntry {
            req_type: "visa-free",
            stay_limit_days: 90,
            notes: "90-day tourist visit; submit MDAC arrival card online.",
            estimated_cost: 0.0,
            portal_url: Some("https://imigresen-online.imi.gov.my/mdac/main"),
        },
        ("US", "ID") => RuleEntry {
            req_type: "e-voa",
            stay_limit_days: 30,
            notes: "Electronic Visa on Arrival (B1), extendable once for +30 days.",
            estimated_cost: 35.0,
            portal_url: Some("https://evisa.imigrasi.go.id/"),
        },
        ("US", "JP") => RuleEntry {
            req_type: "visa-free",
            stay_limit_days: 90,
            notes: "90 days temporary visitor exemption.",
            estimated_cost: 0.0,
            portal_url: Some("https://www.vjw.digital.go.jp/"),
        },
        ("US", "GB") => RuleEntry {
            req_type: "e-visa",
            stay_limit_days: 180,
            notes: "UK Electronic Travel Authorisation (ETA) required prior to travel.",
            estimated_cost: 13.0,
            portal_url: Some("https://www.gov.uk/guidance/apply-for-an-electronic-travel-authorisation-eta"),
        },
        ("US", "IN") => RuleEntry {
            req_type: "e-visa",
            stay_limit_days: 90,
            notes: "Indian e-Tourist Visa (30-day, 1-year, or 5-year options).",
            estimated_cost: 40.0,
            portal_url: Some("https://indianvisaonline.gov.in/evisa/"),
        },
        ("US", "AE") => RuleEntry {
            req_type: "visa-on-arrival",
            stay_limit_days: 30,
            notes: "Free 30-day visit visa granted on arrival.",
            estimated_cost: 0.0,
            portal_url: None,
        },
        ("US", "AL") => RuleEntry {
            req_type: "visa-free",
            stay_limit_days: 365,
            notes: "US citizens can stay up to 1 year visa-free in Albania — great Schengen pivot.",
            estimated_cost: 0.0,
            portal_url: None,
        },

        // Indian Citizens
        ("IN", "TH") => RuleEntry {
            req_type: "visa-free",
            stay_limit_days: 60,
            notes: "60-day visa exemption for Indian passport holders.",
            estimated_cost: 0.0,
            portal_url: Some("https://www.thaievisa.go.th/"),
        },
        ("IN", "VN") => RuleEntry {
            req_type: "e-visa",
            stay_limit_days: 90,
            notes: "90-day single or multiple-entry e-Visa available online.",
            estimated_cost: 25.0,
            portal_url: Some("https://evisa.xuatnhapcanh.gov.vn/"),
        },
        ("IN", "MY") => RuleEntry {
            req_type: "visa-free",
            stay_limit_days: 30,
            notes: "30-day visa-free entry (MDAC registration required).",
            estimated_cost: 0.0,
            portal_url: Some("https://imigresen-online.imi.gov.my/mdac/main"),
        },
        ("IN", "ID") => RuleEntry {
            req_type: "e-voa",
            stay_limit_days: 30,
            notes: "e-VOA available online or on arrival.",
            estimated_cost: 35.0,
            portal_url: Some("https://evisa.imigrasi.go.id/"),
        },
        ("IN", "GE") => RuleEntry {
            req_type: "e-visa",
            stay_limit_days: 30,
            notes: "Apply via Georgia e-Visa portal (exempt if holding valid US/UK/Schengen visa).",
            estimated_cost: 20.0,
            portal_url: Some("https://www.evisa.gov.ge/"),
        },
        ("IN", "TR") => RuleEntry {
            req_type: "visa-required",
            stay_limit_days: 30,
            notes: "Sticker visa required unless holding valid US/UK/Schengen/Ireland visa (eligible for e-Visa).",
            estimated_cost: 60.0,
            portal_url: Some("https://www.evisa.gov.tr/"),
        },
        ("IN", d) if is_schengen_code(d) => RuleEntry {
            req_type: "visa-required",
            stay_limit_days: 90,
            notes: "Schengen Type-C short-stay visa required via consulate/VFS Global.",
            estimated_cost: 95.0,
            portal_url: Some("https://france-visas.gouv.fr/"),
        },
        ("IN", "GB") => RuleEntry {
            req_type: "visa-required",
            stay_limit_days: 180,
            notes: "UK Standard Visitor Visa required prior to travel.",
            estimated_cost: 145.0,
            portal_url: Some("https://www.gov.uk/standard-visitor"),
        },
        ("IN", "US") => RuleEntry {
            req_type: "visa-required",
            stay_limit_days: 180,
            notes: "US B1/B2 tourist/business visa required.",
            estimated_cost: 185.0,
            portal_url: Some("https://ceac.state.gov/"),
        },
        ("IN", "SG") => RuleEntry {
            req_type: "e-visa",
            stay_limit_days: 30,
            notes: "Apply via authorized visa agent or local contact.",
            estimated_cost: 30.0,
            portal_url: Some("https://www.ica.gov.sg/"),
        },

        // UK Citizens
        ("GB", "TH") => RuleEntry {
            req_type: "visa-free",
            stay_limit_days: 60,
            notes: "60-day visa exemption for UK citizens.",
            estimated_cost: 0.0,
            portal_url: None,
        },
        ("GB", "VN") => RuleEntry {
            req_type: "visa-free",
            stay_limit_days: 45,
            notes: "45-day visa-free exemption for UK citizens.",
            estimated_cost: 0.0,
            portal_url: None,
        },
        ("GB", "TR") => RuleEntry {
            req_type: "visa-free",
            stay_limit_days: 90,
            notes: "90 days in any 180-day period.",
            estimated_cost: 0.0,
            portal_url: None,
        },
        ("GB", "ID") => RuleEntry {
            req_type: "e-voa",
            stay_limit_days: 30,
            notes: "Apply online before arrival via Molina portal.",
            estimated_cost: 35.0,
            portal_url: Some("https://evisa.imigrasi.go.id/"),
        },
        ("GB", "US") => RuleEntry {
            req_type: "e-visa",
            stay_limit_days: 90,
            notes: "ESTA authorization required under Visa Waiver Program.",
            estimated_cost: 21.0,
            portal_url: Some("https://esta.cbp.dhs.gov/"),
        },

        // Fallback
        _ => {
            if is_schengen_code(&d) {
                RuleEntry {
                    req_type: "visa-required",
                    stay_limit_days: 90,
                    notes: "Schengen visa typically required; verify with destination consulate.",
                    estimated_cost: 95.0,
                    portal_url: None,
                }
            } else {
                RuleEntry {
                    req_type: "visa-required",
                    stay_limit_days: 30,
                    notes: "Please verify entry requirements with the destination embassy or IATA Timatic.",
                    estimated_cost: 80.0,
                    portal_url: None,
                }
            }
        }
    }
}

pub fn resolve_visa(req: &VisaResolveRequest) -> VisaRequirementResponse {
    let dest = req.destination.to_uppercase();
    let citizenships = if req.citizenships.is_empty() {
        vec!["US".to_string()]
    } else {
        req.citizenships.clone()
    };

    let mut best: Option<(String, RuleEntry)> = None;
    for cit in citizenships {
        let entry = lookup_rule(&cit, &dest);
        match &best {
            None => best = Some((cit.to_uppercase(), entry)),
            Some((_, current)) => {
                if rank(entry.req_type) < rank(current.req_type)
                    || (rank(entry.req_type) == rank(current.req_type)
                        && entry.stay_limit_days > current.stay_limit_days)
                {
                    best = Some((cit.to_uppercase(), entry));
                }
            }
        }
    }

    let (best_cit, entry) = best.unwrap();
    VisaRequirementResponse {
        best_citizenship: best_cit,
        destination: dest.clone(),
        requirement_type: entry.req_type.to_string(),
        stay_limit_days: entry.stay_limit_days,
        notes: entry.notes.to_string(),
        estimated_cost: entry.estimated_cost,
        portal_url: entry.portal_url.map(|s| s.to_string()),
        is_schengen: is_schengen_code(&dest),
    }
}
