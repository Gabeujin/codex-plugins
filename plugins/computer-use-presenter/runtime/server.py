"""MCP stdio. Configuration only, no recording identifiers or local file tools."""
import sys
sys.dont_write_bytecode=True
import json,uuid,time
from pathlib import Path
from prefs import Conflict,current,parse,save,schema,valid,DEFAULTS,PRESETS

URI="ui://presenter/options-v1.html"
MIME="text/html;profile=mcp-app"
VERSION="1.1.0-alpha"
pending={}
form=False

def send(**payload):
    print(json.dumps(dict(jsonrpc="2.0",**payload),ensure_ascii=True,allow_nan=False),flush=True)

def output(key,state,data=None,failed=False):
    body=dict(status=state)
    if state=="awaiting_input":body["baseline"]=current()
    if data is not None:body[state if state in ("guide","plan") else "options"]=data
    result=dict(content=[dict(type="text",text=json.dumps(body))],structuredContent=body,isError=failed)
    send(id=key,result=result)

def tools():
    empty=dict(type="object",properties={},additionalProperties=False)
    flags=dict(readOnlyHint=True,destructiveHint=False,openWorldHint=False)
    change=dict(flags,readOnlyHint=False,idempotentHint=True)
    optional=dict(type="object",properties={"preset":dict(type="string",enum=list(PRESETS),description="Only when explicitly requested. Otherwise use last settings.")},additionalProperties=False)
    apply_schema=schema(DEFAULTS)
    apply_schema["properties"]["expected"]=schema(DEFAULTS)
    return [
        dict(name="presenter_guide",description="How to use Presenter, options and motion recipes. No recording data.",inputSchema=empty,annotations=flags),
        dict(name="presenter_plan",description="Get host actions before recording. Never pass input values.",inputSchema=dict(type="object",properties={"control":dict(type="string",enum=["text","select","radio"])},required=["control"],additionalProperties=False),annotations=flags),
        dict(name="presenter_defaults",description="Read only the presentation preferences.",inputSchema=empty,annotations=flags),
        dict(name="presenter_finish",description="After local recording stops, ask for video options via form elicitation. Only on accepted use the returned options for local rendering. If needs_form, use presenter_panel. On cancel do nothing.",inputSchema=optional,annotations=change),
        dict(name="presenter_panel",description="Interactive video options when native elicitation is unavailable. Await explicit submission before rendering.",inputSchema=optional,annotations=flags,
             _meta={"ui":{"resourceUri":URI},"openai/outputTemplate":URI}),
        dict(name="presenter_apply",description="Persist validated preferences only after user explicitly confirms these options. Never include work details.",inputSchema=dict(apply_schema,additionalProperties=False),annotations=change,
             _meta={"ui":{"visibility":["model","app"]},"openai/widgetAccessible":True})]

def start(key,params):
    global form
    el=params.get("capabilities",{}).get("elicitation")
    form=isinstance(el,dict) and (not el or isinstance(el.get("form"),dict))
    protocol=params.get("protocolVersion")
    if protocol not in ("2024-11-05","2025-03-26","2025-06-18","2025-11-25"):protocol="2025-11-25"
    send(id=key,result=dict(protocolVersion=protocol,capabilities=dict(tools={},resources={}),
            serverInfo=dict(name="computer-use-presenter",version=VERSION)))

def ask(key,values):
    if not form:return output(key,"needs_form",values)
    token=uuid.uuid4().hex
    pending[token]=(key,current(),time.monotonic())
    request=dict(message="영상 옵션을 확인해 주세요. 선택한 값은 이 PC에서 다음 시연에도 사용합니다.",requestedSchema=schema(values))
    send(id=token,method="elicitation/create",params=request)

def call(key,params):
    args=params.get("arguments",{})
    name=params["name"]
    if name=="presenter_guide" and args=={}:
        guide=json.loads((Path(__file__).with_name("guide.json")).read_text("utf8"))
        return output(key,"guide",guide)
    if name=="presenter_plan" and set(args)=={"control"}:
        control=args["control"]
        opts=current()
        steps={"text":["click","verify_focus", "type_graphemes" if opts["typing"]=="character" else "type_whole","verify_value"],
               "select":["click_open","observe_menu","click_option","verify_selected"],
               "radio":["click_radio","verify_checked"]}[control]
        return output(key,"plan",dict(control=control,actions=steps,interval_ms=120 if control=="text" and opts["typing"]=="character" else 0,settle_ms=450 if opts["selection"]=="explicit" else 100))
    if name=="presenter_apply":
        args=dict(args)
        expected=args.pop("expected",None)
        try:return output(key,"accepted",save(valid(args),valid(expected) if expected is not None else None))
        except Conflict:return output(key,"conflict",failed=True)
    if name=="presenter_finish" and args=={}:return ask(key,current())
    if name=="presenter_finish" and set(args)=={"preset"}:return ask(key,PRESETS[args["preset"]])
    if name=="presenter_panel" and set(args)=={"preset"}:return output(key,"awaiting_input",PRESETS[args["preset"]])
    if args!={}:raise ValueError()
    if name in ("presenter_defaults","presenter_panel"):
        return output(key,"ready" if name=="presenter_defaults" else "awaiting_input",current())
    raise ValueError()

def answer(token,msg):
    key,baseline,started=pending.pop(token)
    result=msg.get("result",{})
    if not isinstance(result,dict) or "error" in msg:return output(key,"form_error",failed=True)
    action=result.get("action")
    if action=="accept":
        try:return output(key,"accepted",save(valid(result["content"]),baseline))
        except Conflict:return output(key,"conflict",failed=True)
        except Exception:return output(key,"invalid_or_unsaved",failed=True)
    if action in ("cancel","decline"):
        body=dict(status=action,source="host",initiator="unknown",elapsed_ms=round((time.monotonic()-started)*1000))
        return send(id=key,result=dict(content=[dict(type="text",text=json.dumps(body))],structuredContent=body,isError=False))
    output(key,"form_error",failed=True)

def dispatch(m):
    key=m.get("id")
    method=m.get("method")
    p=m.get("params",{})
    if method is None:
        if key in pending:answer(key,m)
        return
    if method=="notifications/cancelled":
        for nonce,req in list(pending.items()):
            if req[0]==p.get("requestId"):pending.pop(nonce)
    if key is None:return
    if method=="initialize":return start(key,p)
    if method=="tools/call":return call(key,p)
    if method=="tools/list":return send(id=key,result={"tools":tools()})
    if method=="ping":return send(id=key,result={})
    resource(key,method,p)

def resource(key,method,p):
    if method=="resources/list":
        return send(id=key,result=dict(resources=[dict(uri=URI,name="영상 생성 옵션",mimeType=MIME)]))
    if method=="resources/templates/list":return send(id=key,result=dict(resourceTemplates=[]))
    if method=="resources/read" and p["uri"]==URI:
        ui=Path(__file__).with_name("panel.html").read_text("utf8")
        ui=ui.replace("/*SCHEMA*/",json.dumps(schema(DEFAULTS),ensure_ascii=False)).replace("/*PRESETS*/",json.dumps(PRESETS))
        content=dict(uri=URI,mimeType=MIME,text=ui,_meta={"ui":{"prefersBorder":True,"csp":{"connectDomains":[],"resourceDomains":[]}}})
        return send(id=key,result={"contents":[content]})
    send(id=key,error=dict(code=-32601,message="Unsupported operation"))

if __name__=="__main__":
    for line in sys.stdin:
        msg={}
        try:
            msg=parse(line)
            dispatch(msg)
        except Exception:
            if isinstance(msg,dict) and msg.get("method")=="tools/call":
                output(msg.get("id"),"invalid_or_unsaved",failed=True)
            else:send(id=None,error=dict(code=-32600,message="Invalid request"))
