"""Small bounded native XLSX writer for literal private report tables."""
import io,zipfile,re
from xml.etree.ElementTree import Element,SubElement,tostring
NS="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL="http://schemas.openxmlformats.org/package/2006/relationships"
DOCREL="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
CT="http://schemas.openxmlformats.org/package/2006/content-types"
def xml(root):return tostring(root,encoding="utf-8",xml_declaration=True)
def text_value(value):
    value=str(value if value is not None else "")
    value=re.sub(r"[^\x09\x0a\x0d\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]","\ufffd",value)
    if len(value.encode("utf-16-le"))//2>32767:raise ValueError("Spreadsheet cell too long")
    return value
def column(n):
    result=""
    while n:
        n,r=divmod(n-1,26);result=chr(65+r)+result
    return result

def workbook_styles():
    styles=Element("styleSheet",xmlns=NS)
    fonts=SubElement(styles,"fonts",count="2")
    for header in (False,True):
        font=SubElement(fonts,"font")
        if header:SubElement(font,"b")
        SubElement(font,"sz",val="11")
        SubElement(font,"color",rgb="FFFFFFFF" if header else "FF172334")
        SubElement(font,"name",val="Calibri")
    fills=SubElement(styles,"fills",count="3")
    for pattern in ("none","gray125","solid"):
        fill=SubElement(SubElement(fills,"fill"),"patternFill",patternType=pattern)
        if pattern=="solid":
            SubElement(fill,"fgColor",rgb="FF284B63")
            SubElement(fill,"bgColor",indexed="64")
    borders=SubElement(styles,"borders",count="1")
    border=SubElement(borders,"border")
    for edge in ("left","right","top","bottom","diagonal"):SubElement(border,edge)
    SubElement(SubElement(styles,"cellStyleXfs",count="1"),"xf",numFmtId="0",fontId="0",fillId="0",borderId="0")
    xfs=SubElement(styles,"cellXfs",count="2")
    SubElement(xfs,"xf",numFmtId="0",fontId="0",fillId="0",borderId="0",xfId="0")
    header=SubElement(xfs,"xf",numFmtId="0",fontId="1",fillId="2",borderId="0",xfId="0",applyFont="1",applyFill="1",applyAlignment="1")
    SubElement(header,"alignment",vertical="center",wrapText="1")
    SubElement(SubElement(styles,"cellStyles",count="1"),"cellStyle",name="Normal",xfId="0",builtinId="0")
    return xml(styles)

def workbook(sheets):
    if not 1<=len(sheets)<=12:raise ValueError("Invalid sheet count")
    out=io.BytesIO()
    types=Element("Types",xmlns=CT)
    SubElement(types,"Default",Extension="rels",ContentType="application/vnd.openxmlformats-package.relationships+xml")
    SubElement(types,"Default",Extension="xml",ContentType="application/xml")
    SubElement(types,"Override",PartName="/xl/workbook.xml",ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml")
    SubElement(types,"Override",PartName="/xl/styles.xml",ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml")
    wb=Element("workbook",xmlns=NS,attrib={"xmlns:r":DOCREL})
    SubElement(SubElement(wb,"bookViews"),"workbookView")
    items=SubElement(wb,"sheets")
    links=Element("Relationships",xmlns=REL)
    SubElement(links,"Relationship",Id="rIdStyles",Type=DOCREL+"/styles",Target="styles.xml")
    rootlinks=Element("Relationships",xmlns=REL)
    SubElement(rootlinks,"Relationship",Id="rId1",Type=DOCREL+"/officeDocument",Target="xl/workbook.xml")
    seen=set();total=0
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
        for i,(name,headers,rows) in enumerate(sheets,1):
            if not isinstance(name,str) or not 1<=len(name)<=31 or re.search(r"[\\/:?*\[\]]",name) or name.startswith("'") or name.endswith("'") or any(ord(c)<32 for c in name) or name.casefold() in seen or not 1<=len(headers)<=40:raise ValueError("Invalid sheet")
            seen.add(name.casefold())
            path=f"worksheets/sheet{i}.xml"
            SubElement(items,"sheet",name=name,sheetId=str(i),attrib={"r:id":f"rId{i}"})
            SubElement(links,"Relationship",Id=f"rId{i}",Type=DOCREL+"/worksheet",Target=path)
            SubElement(types,"Override",PartName="/xl/"+path,ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
            ws=Element("worksheet",xmlns=NS)
            view=SubElement(SubElement(ws,"sheetViews"),"sheetView",workbookViewId="0")
            SubElement(view,"pane",ySplit="1",topLeftCell="A2",activePane="bottomLeft",state="frozen")
            cols=SubElement(ws,"cols")
            widths=[12]*len(headers)
            data=SubElement(ws,"sheetData")
            from itertools import chain
            for number,row in enumerate(chain([headers],rows),1):
                if len(row)!=len(headers):raise ValueError("Invalid row width")
                total+=len(row)
                if total>250000:raise ValueError("Spreadsheet exceeds bounded cell limit")
                r=SubElement(data,"row",r=str(number),**({"ht":"30","customHeight":"1"} if number==1 else {}))
                for j,value in enumerate(row,1):
                    addr=column(j)+str(number)
                    literal=text_value(value)
                    widths[j-1]=max(widths[j-1],min(60,max((len(line) for line in literal.splitlines()),default=0)+3))
                    style={"s":"1"} if number==1 else {}
                    if type(value) is int and abs(value)<10**15:
                        SubElement(SubElement(r,"c",r=addr,t="n",**style),"v").text=str(value)
                    else:
                        c=SubElement(r,"c",r=addr,t="inlineStr",**style)
                        SubElement(SubElement(c,"is"),"t",attrib={"xml:space":"preserve"}).text=literal
            for j,width in enumerate(widths,1):
                SubElement(cols,"col",min=str(j),max=str(j),width=str(width),customWidth="1")
            SubElement(ws,"autoFilter",ref="A1:"+column(len(headers))+str(number))
            z.writestr("xl/"+path,xml(ws))
        z.writestr("xl/styles.xml",workbook_styles())
        z.writestr("[Content_Types].xml",xml(types))
        z.writestr("_rels/.rels",xml(rootlinks))
        z.writestr("xl/workbook.xml",xml(wb))
        z.writestr("xl/_rels/workbook.xml.rels",xml(links))
    return out.getvalue()

def architecture_xlsx(report):
    devices=[];profiles=[];coverage=[];assignments=[]
    for f in report["functions"]:
        for d in f["devices"]:
            devices.append([f["persona"],d["scope"],d["name"],d["identity_state"],*[ (d["membership"].get(k) or {}).get("name") for k in ("global","collection","site","group")]])
        for family in f["families"]:
            for p in family["profiles"]:profiles.append([f["persona"],family["module"],p["identity"],p["device_count"]])
            for state,count in sorted(family["coverage"].items()):coverage.append([f["persona"],family["module"],state,count])
    for a in report["assignments"]:assignments.append([a["persona"],a["module"],a["observations"]])
    return workbook([("Overview",["Field","Value"],[["Capture",report.get("captured_at")],["Assignment evidence",report["assignment_status"]],["Mixed capture times",str(report["mixed_capture_times"])],["Scope","Private captured inventory only; not verified deployment"]]),
                     ("Devices",["Function","Scope ID","Device","Identity evidence","Global","Collection","Site","Group"],devices),
                     ("Profiles",["Function","Family","Profile identity","Observed devices"],profiles),
                     ("Coverage",["Function","Family","State","Observations"],coverage),
                     ("Assignments",["Function","Family","Records"],assignments)])


def audit_collection_xlsx(snapshot,document,report):
    import json
    summaries=[];coverage=[];observations=[]
    for rule,result in zip(document["rules"],report["rules"]):
        summaries.append([rule["name"],rule["persona"],rule["module"],rule.get("scope",""),rule.get("identity",""),rule["field"],rule["operator"],json.dumps(rule["expected"],ensure_ascii=False),result["state"],len(result["rows"]),result.get("selected_devices"),result.get("uncertain_membership")])
        for state,count in sorted(result.get("coverage",{}).items()):coverage.append([rule["name"],state,count])
        for row in result["rows"]:
            observations.append([rule["name"],row["scope"],row["identity"],row["status"],json.dumps(row["value"],ensure_ascii=False) if "value" in row else "Unavailable"])
    return workbook([("Overview",["Field","Value"],[["Capture",snapshot],["Collection",document["name"]],["Interpretation","Bounded captured evidence, not verified compliance or deployment"]]),
                     ("Rules",["Rule","Function","Family","Scope","Identity","Field","Operator","Expected JSON","Evaluation","Rows","Selected devices","Uncertain membership"],summaries),
                     ("Coverage",["Rule","Collection evidence","Device scopes"],coverage),
                     ("Observations",["Rule","Device scope","Identity","Evidence","Captured JSON"],observations)])


def assignment_matrix_xlsx(snapshot,persona,module,report,*,profile_filter="",device_filter="",cohort=""):
    rows=[]
    names={d["id"]:d["name"] for d in report["devices"]}
    for profile in report["rows"]:
        for cell in profile["cells"]:
            rows.append([profile["identity"],cell["scope"],names[cell["scope"]],cell["state"],len(cell["assignments"])])
    return workbook([("Overview",["Field","Value"],[["Capture",snapshot],["Function",persona],["Profile family",module],["Profile filter",profile_filter],["Device filter",device_filter],["Cohort",cohort],["Uncertain membership",report["uncertain_membership"]],["Matching profiles",report["profile_total"]],["Matching devices",report["device_total"]],["Profile offset",report["offset"]],["Device offset",report["device_offset"]],["Scope","Current bounded matrix window only; body visibility does not establish deployment"]]),
                     ("Visibility",["Library profile","Device scope","Device name","Captured visibility","Assignment observations"],rows)])


def project_review_xlsx(project,plan):
    import json
    proposals=[];sources=[];recipients=[];references=[];transitive=[];contexts=[]
    cleanup={identity:i for i,identity in enumerate(plan["cleanup_review_order"],1)}
    for position,finding in enumerate(plan["recommendations"],1):
        destination=finding.get("selected_destination") or {}
        proposals.append([position,finding["id"],finding["action"],finding["persona"],finding["module"],finding["identity"],destination.get("kind","inheritance"),destination.get("scope"),"; ".join(finding.get("blockers",[])),cleanup[finding["id"]],str(finding["destination_prerequisites"].get("truncated",False))])
        for row in finding["sources"]:sources.append([finding["id"],row["scope"],row["kind"]])
        for kind,rows in finding["recipient_evidence"].items():
            for row in rows:recipients.append([finding["id"],kind,row["scope"],row.get("name")])
        for row in finding["destination_prerequisites"]["references"]:
            references.append([finding["id"],row["persona"],row["scope"],row["target_module"],row["target"] if row["target"] is not None else json.dumps(row.get("target_member_ranges")),json.dumps(row["path"]),row["status"]])
        for row in finding["destination_prerequisites"].get("transitive_prerequisites",{}).get("rows",[]):
            transitive.append([finding["id"],row["persona"],row["scope"],row["depth"],row["source_module"],row["source"],row["target_module"],row["target"] if row["target"] is not None else json.dumps(row.get("target_member_ranges")),json.dumps(row["path"]),row["status"]])
        for row in finding["destination_prerequisites"].get("context_observations",[]):
            contexts.append([finding["id"],row["persona"],row["scope"],"; ".join(row["roles"]),str(row["membership_known"])])
    return workbook([("Overview",["Field","Value"],[["Project",project["name"]],["Notes",project["note"]],["Capture",plan["selection_manifest"]["snapshot"]],["Project ID",project.get("id","")],["Parent revision",project.get("parent","")],["Interpretation","Independently reconstructed offline review only; no deployment approval"]]+[[k,json.dumps(v,ensure_ascii=False)] for k,v in plan["validation"].items()]),
                     ("Proposals",["Review order","Proposal ID","Action","Function","Family","Identity","Destination kind","Destination scope","Review blockers","Cleanup review order","Prerequisites truncated"],proposals),
                     ("Sources",["Proposal ID","Scope","Scope kind"],sources),
                     ("Recipients",["Proposal ID","Membership evidence","Device scope","Device name"],recipients),
                     ("Prerequisites",["Proposal ID","Function","Scope","Target family","Target","Field path","Evidence"],references),
                     ("Transitive prerequisites",["Proposal ID","Function","Scope","Depth","Source family","Source","Target family","Target","Field path","Evidence"],transitive),
                     ("Review contexts",["Proposal ID","Function","Scope","Context roles","Membership known"],contexts)])


def consistency_xlsx(snapshot,persona,module,report,*,cohort="",keyword=""):
    profiles=[];variants=[];states=[]
    for row in report["rows"]:
        profiles.append([row["identity"],len(row["variants"]),row["states"].get("definition_observed",0)])
        for i,group in enumerate(row["variants"],1):
            for sid in group["devices"]:variants.append([row["identity"],i,sid])
        for state,count in sorted(row["states"].items()):states.append([row["identity"],state,count])
    return workbook([("Overview",["Field","Value"],[["Capture",snapshot],["Function",persona],["Family",module],["Cohort",cohort],["Identity search",keyword],["Known devices",report["devices"]],["Uncertain membership",report["uncertain_membership"]],["Matching identities",report["total"]],["Offset",report["offset"]],["Scope","Current bounded window; literal variants are not compliance verdicts"]]),
                     ("Profiles",["Identity","Literal variants","Qualified devices"],profiles),
                     ("Variant membership",["Identity","Variant","Device scope"],variants),
                     ("Profile evidence",["Identity","Evidence state","Observations"],states),
                     ("Collection coverage",["Collection state","Devices"],sorted(report["coverage"].items()))])


def customer_assessment_xlsx(report, *, bundle=None):
    coverage=report["coverage"];actions=report["actions"];engineering=report["engineering"]
    expected,parsed,confirmed=(coverage.get(k,0) for k in ("expected","parsed","count_confirmed"))
    sheets = [("Overview",["Metric","Value"],[["Capture",report.get("captured_at")],["Device/function pairs",report["device_function_pairs"]],["Expected structured scope views",expected],["Parsed views",parsed],["Count-confirmed views",confirmed],["Mixed capture times",str(bool((report.get("checkpoint") or {}).get("mixed_capture_times")))],["Interpretation","Aggregate captured review only; counts overlap and do not establish deployment readiness"]]),
                     ("Optimization",["Opportunity","Observed groups"],[["Matching local overrides",actions.get("remove_override",0)],["Repeated local profiles",actions.get("promote_local",0)],["Matching Library profiles",actions.get("reuse_library",0)],["Duplicate Library definitions",engineering["duplicate_groups"]],["Repeated port settings",engineering["repeated_port_groups"]],["Divergent policy variants",report["variants"]["groups"]]]),
                     ("Evidence gaps",["Observation","Count"],[["Unparsed structured scope views",expected-parsed],["Ambiguous structured views (subset)",coverage.get("ambiguous_views",0)],["Individual-only name mismatches",report["identity_collisions"].get("individual_only_groups",0)],["Parsed without count confirmation",parsed-confirmed],["Unresolved references",engineering["unresolved_references"]],["Conditional NAC observations",engineering["conditional_nac_observations"]],["Similar exact identity groups",report["identity_collisions"]["groups"]],["Contradictory policy bodies",report["policy_rules"]["individual_conflict_groups"]],["Unresolved assignment scopes",report["assignments"]["unknown_scopes"]],["Unsupported policy groups",report["policy_rules"]["groups_with_unsupported_rules"]]])]

    if bundle is not None:
        from .customer_qualification_report import customer_qualification
        detail=customer_qualification(bundle)
        sheets += [("Qualification basis", ["Field","Value"], [["Basis",detail["basis"]],["Limitation",detail["limitation"]]]),
                   ("Module qualification", detail["headers"], [detail["totals"],*detail["rows"]])]
    return workbook(sheets)


def scope_health_xlsx(snapshot,persona,grouping,records,*,selected=None):
    rows=[]; recipients=[]
    parent=selected or {}
    for row in records:
        counts=row["counts"]
        state="ambiguous" if row["scope_ambiguous"] else "membership_unknown" if row["membership_unknown"] or parent.get("membership_unknown") else "observed"
        rows.append([row["persona"],row["scope"],row["name"],state,
            row["devices"],*[counts.get(k,0) for k in ("module_observations","qualified_modules","expected_views","parsed_views","count_confirmed_views","ambiguous_views","source_disagreements","global_matches","local_definitions")]])
        for device in row["device_ids"]:
            recipients.append([row["persona"],row["scope"],row["name"],device,state])
    return workbook([("Overview",["Field","Value"],[["Capture",snapshot],["Function",persona or "All captured functions"],
        ["Grouping",grouping],["Parent scope",parent.get("name") or "All selected scopes"],
        ["Parent scope ID",parent.get("scope")],["Parent type",parent.get("kind")],
        ["Device/function pairs",sum(row["devices"] for row in records)],
        ["Interpretation","Captured evidence only. Not a compliance or deployment health score. Ambiguous views are included in unparsed observations. Recipient rows identify captured selectors, not verified deployment."]]),
        ("Scope evidence",["Function","Scope ID","Scope","Identity / membership","Device pairs","Module observations","Comparable modules","Expected views","Parsed views","Count-confirmed views","Ambiguous views","Source disagreements","Global matches","Local definitions"],rows),
        ("Captured recipients",["Function","Cohort scope ID","Cohort","Device scope ID","Cohort evidence"],recipients)])
