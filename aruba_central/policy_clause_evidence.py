"""Shared captured policy clause diagnostics and targeted review counts."""
def policy_clause_gaps(groups):
    from collections import Counter
    from .policy_service_review import SERVICE_SHAPES
    from .policy_transport_review import PORT_CLAUSE_SHAPES
    service, transport=Counter(),Counter()
    conditional_service,conditional_transport=0,Counter()
    for group in groups:
        for loc in group.get("service_definition_evidence",[]):
            for ref in loc["references"]:
                if ref.get("conditional_single_port") is not None:
                    conditional_service+=1
                if ref.get("status")=="service_schema_unqualified":
                    shape=ref.get("definition_shape")
                    service[shape if shape in SERVICE_SHAPES else "unknown"]+=1
        for row in group.get("transport_evidence",[]):
            for side in ("source_port","destination_port"):
                clause=row[side]
                if clause.get("conditional_single_port") is not None:
                    conditional_transport[side]+=1
                if clause["state"]=="unqualified":
                    shape=clause.get("shape")
                    transport[side,shape if shape in PORT_CLAUSE_SHAPES else "unknown"]+=1
    return {"service":[{"shape":s,"observations":n} for s,n in sorted(service.items())],
            "transport":[{"side":side,"shape":s,"observations":n} for (side,s),n in sorted(transport.items())],
            "conditional_single_port_service_observations":conditional_service,
            "conditional_single_port_transport_clauses":dict(sorted(conditional_transport.items()))}

CLAUSE_FILTERS = {
    "clause:service_min_only": "Service: conditional single port",
    "clause:service_alg": "Service: ALG configuration",
    "clause:source_min_only": "Source port: conditional single port",
    "clause:destination_min_only": "Destination port: conditional single port",
}


def clause_review_counts(gaps):
    """Fixed review categories; conditional previews never imply qualification."""
    transport = gaps["conditional_single_port_transport_clauses"]
    return {
        "clause:service_min_only": gaps["conditional_single_port_service_observations"],
        "clause:service_alg": sum(row["observations"] for row in gaps["service"] if row["shape"] == "alg_configuration"),
        "clause:source_min_only": transport.get("source_port", 0),
        "clause:destination_min_only": transport.get("destination_port", 0),
    }
