import os
from playwright.sync_api import sync_playwright
def main():
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        page=browser.new_page(viewport={"width":390,"height":844},device_scale_factor=1)
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.goto("http://127.0.0.1:8765",wait_until="networkidle")
        assert page.get_by_text("Great help for").count()>0
        page.get_by_role("button",name="Find my match →").click()
        page.get_by_role("heading",name="Your recommended professionals").wait_for(timeout=10000)
        page.get_by_role("button",name="Continue with this professional →").click()
        page.locator('#wizard textarea[name="issue"]').fill("Air conditioner stops working after 20 minutes")
        page.get_by_role("button",name="Continue →").click()
        page.locator('#wizard input[name="slot"]').fill("2027-02-05T10:00")
        page.get_by_role("button",name="Continue →").click()
        page.get_by_role("button",name="Submit test request").click()
        assert page.get_by_text("Your service activity").count()>0
        page.get_by_role("button",name="For pros").click()
        page.get_by_role("button",name="Accept request").click()
        page.get_by_role("button",name="Send an estimate").click()
        page.locator('#quoteForm input[name="labor"]').fill("400")
        page.locator('#quoteForm input[name="materials"]').fill("100")
        page.get_by_role("button",name="Send estimate").click()
        page.get_by_role("button",name="Find services").click()
        page.get_by_role("button",name="Approve $500.00").click()
        page.get_by_role("button",name="For pros").click()
        page.get_by_role("button",name="Start work").click()
        page.get_by_role("button",name="Mark work complete").click()
        page.get_by_role("button",name="Find services").click()
        page.get_by_role("button",name="Simulate payment").click()
        page.get_by_role("button",name="Confirm simulated payment").click()
        page.get_by_role("button",name="Leave a review").click()
        page.locator('#reviewForm textarea[name="body"]').fill("Very helpful and easy to coordinate the service.")
        page.get_by_role("button",name="Publish test review").click()
        page.get_by_role("button",name="Operations").click()
        assert page.get_by_text("$40.00").count()>0
        page.screenshot(path="/tmp/zolly-mobile-e2e.png",full_page=True)
        assert not errors, errors
        browser.close()
if __name__=="__main__":main()
