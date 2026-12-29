"""A refused Gemini key still gives an answer from the data, and typed health words are never
lost while the page is waiting for its first reading."""
import asyncio
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from google.genai import errors

from agents import model, situation
from app import chat, main
from tests.test_http_api import _fake_runner, _sse

ROOT = Path(__file__).resolve().parents[1]
node = shutil.which("node") or "/opt/homebrew/bin/node"
client = TestClient(main.app)


def _refusal(code, message, reason=None):
    details = [{"reason": reason}] if reason else []
    return errors.ClientError(code, {"error": {"code": code, "message": message, "details": details}})


REFUSED = [
    _refusal(400, "API key not valid. Please pass a valid API key.", "API_KEY_INVALID"),
    _refusal(400, "API key expired. Please renew the API key.", "API_KEY_INVALID"),
    _refusal(401, "Request had invalid authentication credentials."),
    _refusal(403, "Your API key was reported as leaked."),
    ValueError("No API key was provided. Please pass a valid API key."),
]


@pytest.mark.parametrize("refusal", REFUSED)
def test_a_refused_key_gives_the_answer_from_the_data(monkeypatch, refusal):
    main._ask_hits.clear()
    monkeypatch.setattr(chat, "plain_answer", lambda *a: ("From the data", None))
    _fake_runner(monkeypatch, boom=refusal)
    body = client.post("/api/ask", json={"question": "Is Delhi safe?"})
    assert body.status_code == 200 and body.json()["plain"] is True      # "plain" is what the daily site check reports
    frames = _sse(client.post("/api/ask/stream", json={"question": "Is Delhi safe?"}))
    assert [f["type"] for f in frames] == ["session", "revise", "delta", "done"]


@pytest.mark.parametrize("fault", [_refusal(400, "Invalid JSON payload received."), ValueError("a bug")])
def test_a_fault_of_our_own_is_not_hidden_as_a_refused_key(monkeypatch, fault):
    main._ask_hits.clear()
    monkeypatch.setattr(chat, "plain_answer", lambda *a: ("From the data", None))
    _fake_runner(monkeypatch, boom=fault)
    assert not model.key_refused(fault)
    assert client.post("/api/ask", json={"question": "Is Delhi safe?"}).status_code == 503


def test_all_the_models_together_get_a_limited_time_to_read_a_situation(monkeypatch):
    asked = []

    class Slow:
        class aio:
            class models:
                @staticmethod
                async def generate_content(model, **_):
                    asked.append(model)
                    await asyncio.sleep(5)
    monkeypatch.setattr(situation, "_client", lambda: Slow)
    monkeypatch.setattr(situation, "PATIENCE", 0.2)
    monkeypatch.setattr(situation, "LONGEST", 0.3)
    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(situation._generate("x"))
    assert len(asked) == 2          # the third had no time left


PAGE = """
const els={},make=()=>({innerHTML:'',textContent:'',value:'',disabled:false,on:{},addEventListener(k,f){this.on[k]=f},
  classList:{add(){},remove(){}},querySelector(){return null},scrollIntoView(){}});
const document={getElementById:id=>els[id]||(els[id]=make()),activeElement:null};
const window={},matchMedia=()=>({matches:false}),textSafeColor=()=>'red',pollutantLabel=p=>p,reduceMotion=true;
let CITY='Delhi';const sent=[];
const fetch=(url,o)=>new Promise((ok,no)=>{const b=JSON.parse(o.body);
  if(o.signal)o.signal.addEventListener('abort',()=>no(new Error('aborted')));
  sent.push({...b,answer:head=>ok({ok:true,json:async()=>({city:b.city,day:'now',days:['now'],doing:'walk',who:b.text?['asthma']:b.who,
    air:{aqi:100,source:'live',advice:{raised_by:null},category:{key:'m',color:'red',label:'M'}},headline:head,why:[],steps:[],signs:[],
    note:[],emergency:'',read_by:'ai',options:{people:[],plans:[]}})}),fail:()=>no(new Error('gone'))})});
const rest=()=>new Promise(r=>setTimeout(r,0)),type=t=>{document.getElementById('advText').value=t;els.advForm.on.submit({preventDefault(){}})};
const see=()=>[els.advOut.innerHTML.replace(/<[^>]*>/g,' ').trim().split(/  +/)[0],els.advGo.disabled];
const click=k=>els.advPick.on.click({target:{closest:()=>({dataset:{adv:k},setAttribute(){}})}});
"""


def page(tmp_path, steps):
    script = tmp_path / "a.js"
    script.write_text(PAGE + (ROOT / "app/static/advice.js").read_text()
                      + "\n(async()=>{const out=[];" + steps + ";console.log(JSON.stringify(out));process.exit(0)})()")
    ran = subprocess.run([node, str(script)], capture_output=True, text=True, timeout=20)
    assert ran.returncode == 0, ran.stderr
    return json.loads(ran.stdout)


def test_the_first_reading_does_not_throw_away_typed_words(tmp_path):
    waiting, during, after, asked = page(tmp_path, """
      window.adviceWaiting();type('I have asthma');out.push(see());
      window.loadAdvice();await rest();out.push(see());
      sent[0].answer('Typed');await rest();out.push(see(),sent.length)""")
    assert "Reading your situation" in waiting[0] and waiting[1] is True
    assert during == waiting and after == ["Typed", False] and asked == 1


def test_a_failed_reading_or_another_pollutant_keeps_the_typed_answer(tmp_path):
    shown = page(tmp_path, """
      type('I have asthma');sent[0].answer('Typed');await rest();
      window.adviceWaiting('There is no reading');out.push(see());window.loadAdvice();await rest();out.push(see())""")
    assert shown == [["Typed", False]] * 2


def test_another_city_or_a_button_replaces_the_typed_answer(tmp_path):
    left, late, city, button = page(tmp_path, """
      type('I have asthma');CITY='Mumbai';window.adviceWaiting();out.push(see());
      sent[0].answer('Typed');await rest();out.push(see());
      window.loadAdvice();sent[1].answer('Mumbai');await rest();out.push(see());
      type('I have asthma');sent[2].answer('Typed');await rest();click('doing:walk');sent[3].answer('Button');await rest();
      window.loadAdvice();out.push([see()[0],sent.length])""")
    assert "Waiting" in left[0] and left[1] is False         # the button works again
    assert late == left and city == ["Mumbai", False] and button == ["Button", 5]


def test_after_a_failure_the_button_works_and_the_general_advice_can_load(tmp_path):
    failed, general = page(tmp_path, """
      type('I have asthma');sent[0].fail();await rest();out.push(see());
      window.loadAdvice();sent[1].answer('General');await rest();out.push(see())""")
    assert "could not be loaded" in failed[0] and failed[1] is False and general == ["General", False]


def test_general_advice_that_was_put_off_loads_when_the_typed_request_fails(tmp_path):
    shown, says_so = page(tmp_path, """
      type('I have asthma');window.loadAdvice();sent[0].fail();await rest();sent[1].answer('General');await rest();
      out.push(see(),els.advOut.innerHTML.includes('Your words could not be read'))""")
    assert shown == ["General", False] and says_so is True


def test_general_advice_cut_off_by_typing_loads_again_when_the_typed_request_fails(tmp_path):
    shown, asked = page(tmp_path, """
      window.loadAdvice();type('I have asthma');sent[1].fail();await rest();sent[0].answer('Late');await rest();
      if(sent[2])sent[2].answer('General');await rest();out.push(see(),sent.length)""")
    assert shown == ["General", False] and asked == 3
