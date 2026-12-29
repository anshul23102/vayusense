"""The chat's Speak button: the page may use the microphone, and says why when it cannot."""
import json
import re
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from app.main import app

node = shutil.which("node") or "/opt/homebrew/bin/node"
client = TestClient(app)


@pytest.mark.parametrize("path,allowed", [("/city/delhi", "(self)"), ("/", "()"), ("/dashboard", "()"), ("/api/cities", "()")])
def test_only_pages_with_the_button_may_use_the_microphone(path, allowed):
    policy = client.get(path).headers["permissions-policy"]
    assert f"microphone={allowed}" in policy and "camera=()" in policy and "geolocation=()" in policy


PAGE = """
const els={},el=()=>({value:'',textContent:'',maxLength:40,hidden:true,focus(){},setAttribute(){},classList:{add(){},remove(){}}});
const $=id=>els[id]||(els[id]=el());let made=[];
class Fake{constructor(){made.push(this)}start(){}stop(){this.onend()}abort(){this.aborted=true}}
const window={SpeechRecognition:Fake};const navigator={language:'en-IN'};
const heard=(m,t)=>m.onresult({results:[[{transcript:t}]]}),see=()=>[$('q').value,$('askMic').textContent,$('micNote').textContent];
"""


def speak(tmp_path, steps):
    text = client.get("/city/delhi").text
    code = re.search(r"let MIC=null;.*?hidden=false;", text, re.S).group(0)
    script = tmp_path / "m.js"
    script.write_text(PAGE + code + steps)
    out = subprocess.run([node, str(script)], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_speech_lands_after_typed_words_and_fits_the_box(tmp_path):
    during, after, long = speak(tmp_path, """
      $('q').value='In Pune,';toggleMic();heard(made[0],'will it rain');const a=see();toggleMic();const b=see();
      toggleMic();heard(made[1],'x'.repeat(99));console.log(JSON.stringify([a,b,$('q').value.length]))""")
    assert during[:2] == ["In Pune, will it rain", "Listening"] and "Your browser" in during[2]
    assert after == ["In Pune, will it rain", "Speak", ""] and long == 40


def test_a_blocked_microphone_is_explained(tmp_path):
    _, button, note = speak(tmp_path, "toggleMic();made[0].onerror({error:'not-allowed'});made[0].onend();console.log(JSON.stringify(see()))")
    assert button == "Speak" and "microphone is blocked" in note


def test_words_heard_after_asking_do_not_refill_the_box(tmp_path):
    box, button, aborted = speak(tmp_path, """
      toggleMic();heard(made[0],'hello');dropMic();$('q').value='';heard(made[0],'hello again');made[0].onend();
      console.log(JSON.stringify([$('q').value,$('askMic').textContent,made[0].aborted]))""")
    assert (box, button, aborted) == ("", "Speak", True)
