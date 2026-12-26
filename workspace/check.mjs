import { chromium, firefox } from "playwright-core";
import { spawn, execFileSync } from "node:child_process";
import { mkdtempSync } from "node:fs";
import { join } from "node:path";
import assert from "node:assert/strict";
import { setTimeout as wait } from "node:timers/promises";

const origin="http://127.0.0.1:8720", root=process.cwd();
assert(process.env.RUNNER_TEMP && process.env.GITHUB_ACTIONS==="true");
const cwd=mkdtempSync(join(process.env.RUNNER_TEMP,"forge-workspace-"));
const python=join(root,".venv/bin/python");
const env={...process.env,PYTHONPATH:root};
const server=spawn(python,[join(root,"cloud.py")],{cwd,env,stdio:"inherit"});
let browser;
try{
  for(let i=0;i<100;i++){
    assert.equal(server.exitCode,null);
    try{if((await fetch(origin)).ok)break}catch{}
    await wait(100);
  }
  browser=process.env.QA_BROWSER==="firefox"?await firefox.launch():await chromium.launch({channel:"chrome"});
  const page=await browser.newPage();
  const errors=[];
  page.on("pageerror",e=>errors.push(e.name));
  page.on("request",r=>{
    if(!r.url().startsWith(origin+"/")||r.postData()?.includes("synthetic-passphrase"))errors.push("Unexpected disclosure");
  });
  page.setDefaultTimeout(12000);
  const click=name=>page.getByRole("button",{name,exact:true}).click();
  const creds=async()=>{
    await page.fill("#name","developer");
    await page.fill("#pass","synthetic-passphrase-for-testing");
  };
  await page.addInitScript({path:"node_modules/axe-core/axe.min.js"});
  const audit=async()=>{
    const issues=await page.evaluate(async()=>(await window.axe.run(document,{
      runOnly:{type:"tag",values:["wcag2a","wcag2aa","wcag21a","wcag21aa"]}
    })).violations.map(v=>[v.id,v.nodes.map(n=>n.target)]));
    assert.deepEqual(issues,[]);
  };
  await page.goto(origin);
  await audit();
  await creds();await click("Create account");
  await click("Manage projects →");
  await page.fill("#project","Example checkout");await click("Create project");
  await click("Enable summary sharing");await click("Pair agent");
  const ticket=await page.locator("#detail code").innerText();
  await click("Close");
  execFileSync(python,["-c",`import share,httpx,sys
with httpx.Client(base_url=share.BASE,trust_env=False) as client:
    sender=share.Sender(client,input())
    sender.send()
    sender.send("a"*64,dict(score=85.0,p95=43.0,samples=10,errors=1,recovery=142.0,checks=10,passed=9))
`],{input:ticket+"\n",cwd,env});
  await click("History");
  await click("View report");
  assert((await page.locator("#detail").innerText()).includes("142 ms"));
  await click("Close");await click("Access");
  await page.getByText(/Online ·/).waitFor();
  await click("Revoke device");
  await page.getByText("No active devices.").waitFor();
  await click("Sign out");
  await creds();
  await page.fill("#pass","synthetic-passphrase-wrong");
  await click("Sign in");
  await page.getByText(/Invalid local passphrase/).waitFor();
  assert(await page.locator("#desk").isHidden());
  await creds();await click("Sign in");
  await page.locator("#desk").waitFor();
  for(const width of [1440,768,375,320]){
    await page.setViewportSize({width,height:900});
    for(const section of ["Overview","History","Projects","Access"]){
      await click(section);
      await page.waitForTimeout(150);
      if(width===1440||width===375)await audit();
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),section+" "+width);
    }
    console.log("PASS workspace layout",width);
  }
  await click("Projects");await click("Disable sharing");await click("Archive");await click("Restore");
  await click("Sign out");
  await page.locator("#auth").waitFor();
  await creds();await page.fill("#name","second_workspace");await click("Create account");
  await click("History");
  await page.getByText("No shared reports for this selection.").waitFor();
  assert.equal(await page.getByText(/Example checkout/).count(),0);
  await click("Sign out");
  await page.locator("#auth").waitFor();
  assert.deepEqual(errors,[]);
  console.log("PASS workspace identity, consent, signed reporting, health and revocation");
}finally{
  if(browser)await browser.close();
  server.kill();
}