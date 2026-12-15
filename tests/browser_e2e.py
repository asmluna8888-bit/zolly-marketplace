from playwright.sync_api import sync_playwright

def main():
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        page=browser.new_page(viewport={"width":390,"height":844})
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.goto("http://127.0.0.1:8765",wait_until="networkidle")
        page.get_by_role("button",name="Load test scenarios").click()
        page.locator(".request").first.wait_for(timeout=10000)
        assert page.locator(".request").count()==3
        page.get_by_role("button",name="Offer appointment").first.click()
        page.locator("#step-form input").fill("Friday at 10 AM")
        page.locator("#step-form button[type=submit]").click()
        page.locator("#modal-backdrop").wait_for(state="hidden")
        page.get_by_role("button",name="Customer experience").click()
        page.get_by_role("button",name="Confirm appointment").first.click()
        page.locator("#confirm-step").click()
        page.locator("#modal-backdrop").wait_for(state="hidden")
        page.get_by_role("button",name="Business dashboard").click()
        page.get_by_role("button",name="Mark started").first.click()
        page.locator("#confirm-step").click()
        page.locator("#modal-backdrop").wait_for(state="hidden")
        page.get_by_role("button",name="Mark completed").first.click()
        page.locator("#confirm-step").click()
        page.locator("#modal-backdrop").wait_for(state="hidden")
        page.get_by_role("button",name="Activity & audit trail").click()
        assert page.get_by_text("work completed",exact=False).count()>0
        assert not errors, errors
        browser.close()
if __name__=="__main__": main()
