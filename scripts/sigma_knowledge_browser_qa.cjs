/* Optional staging-only browser test. Requires existing Playwright and Chromium.
   Run against a fresh private feedback database; all submissions are synthetic.
   This developer smoke is not independent Sigma User Tester certification. */
"use strict";
const assert = require("node:assert/strict");
const {chromium} = require(process.env.SIGMA_PLAYWRIGHT_MODULE || "playwright");
const baseURL = process.env.SIGMA_KNOWLEDGE_QA_URL;
if (!baseURL || !/^http:\/\/127\.0\.0\.1:\d+$/.test(baseURL)) throw Error("Provide a dedicated local staging URL");
const path = require("node:path");
const output = process.env.SIGMA_KNOWLEDGE_QA_OUTPUT || "/tmp";
async function main() {
 const browser = await chromium.launch({executablePath:process.env.SIGMA_CHROMIUM_PATH, headless:true});
 try {
   const page=await browser.newPage({viewport:{width:1440,height:1000}});
   const errors=[];page.on("pageerror",e=>errors.push(e.message));
   await page.goto(baseURL,{waitUntil:"networkidle"});
   assert.ok(Number((await page.locator("#total").innerText()).replace(/,/g,""))>=374);
   assert.equal(await page.locator("#cards article").count(),12);
   await page.screenshot({path:path.join(output,"sigma-knowledge-desktop.png")});
   const click=async(name)=>page.getByRole("button",{name,exact:true}).click();
   const visible=async(sel)=>await sel.waitFor({state:"visible"});
   const text=async (sel,value)=>{await page.waitForFunction(({sel,value})=>document.querySelector(sel)?.textContent?.includes(value),{sel,value});};
   const search=async(q)=>{await page.locator("#query").fill(q);await click("Search");};
   await search("Firecrawl");
   await page.locator("article").filter({has:page.getByRole("heading",{name:"Firecrawl",exact:true})}).getByRole("button",{name:"View guide"}).click();
   await visible(page.getByRole("heading",{name:"Advantages",exact:true}));
   await click("Rate 5 out of 5");
   await text("#detail-feedback","Received for moderation");
   await click("Rate 5 out of 5");
   await text("#detail-feedback","This contribution is already recorded");
   await click("Report issue");
   await page.locator("#report-reason").selectOption("outdated information");
   await click("Send report");
   await text("#report-feedback","Received for moderation");
   await click("Close report");
   await click("Submit resource");
   await page.locator("#suggest-name").fill("Browser QA fixture");
   await page.locator("#suggest-url").fill("https://example.org/qa-fixture");
   await page.locator("#suggest-kind").selectOption("link");
   await page.locator("#suggest-reason").fill("Synthetic browser test; not a real submission.");
   await page.locator("#suggest-confirm").check();
   await click("Send for review");
   await text("#submission-feedback","Received for moderation");
   await click("Close submission");
   await click("Reset filters");
   await click("Build a chatbot");
   await visible(page.locator("#goal-path"));
   await visible(page.locator("#goal-path").getByRole("heading",{name:"RAG, embeddings, retrieval and agentic AI",exact:true}));
   await click("Reset filters");
   await page.locator("#platform").selectOption("Claude");
   await visible(page.locator("#cards article").first());
   assert.ok((await page.locator("#cards article").first().innerText()).match(/Claude|Any AI assistant/i));
   await page.locator("#cost").selectOption("free");
   await visible(page.locator("#cards article").first());
   await click("Reset filters");
   await search("zzzz_nonexistent_unknown");
   await visible(page.getByRole("heading",{name:"No matching references",exact:true}));
   await page.locator("#clear-filters").click();
   await click("Next");
   await text("#page-number","Page 2");
   await click("Previous");
   await text("#page-number","Page 1");
   assert.equal(errors.length,0,errors.join("\n"));
   const mobile=await browser.newPage({viewport:{width:390,height:844},isMobile:true,deviceScaleFactor:2,hasTouch:true});
   await mobile.goto(baseURL,{waitUntil:"networkidle"});
   assert.ok(await mobile.evaluate(()=>document.documentElement.scrollWidth)<=390);
   await mobile.screenshot({path:path.join(output,"sigma-knowledge-mobile.png")});
   await mobile.locator("#query").fill("Firecrawl");
   await mobile.getByRole("button",{name:"Search",exact:true}).click();
   await mobile.locator("article").filter({has:mobile.getByRole("heading",{name:"Firecrawl",exact:true})}).getByRole("button",{name:"View guide"}).click();
   await visible(mobile.getByRole("dialog").getByRole("heading",{name:"Firecrawl",exact:true}));
   await mobile.getByRole("button",{name:"Close resource details"}).click();
   console.log("Desktop + mobile Chromium: search/filter/goals/detail/pagination, submit/report/rate/duplicate, empty result, no page errors PASS");
 } finally { await browser.close(); }
}
main().catch(error=>{console.error(error);process.exitCode=1;});
