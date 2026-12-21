"""Browser smoke test; run separately from stdlib unittest."""
import tempfile
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright
from radar.local_ui import LocalState, create_server
from radar.main import write_json

def main():
    with tempfile.TemporaryDirectory() as d:
        state=LocalState(Path(d))
        server=create_server(state,0)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        base=f"http://127.0.0.1:{server.server_port}"
        screenshots=Path("ui-preview")
        screenshots.mkdir(exist_ok=True)
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(args=["--no-sandbox"])
                page=browser.new_page(viewport={"width":1440,"height":1000},device_scale_factor=1)
                errors=[]
                page.on("pageerror",lambda e:errors.append(str(e)))
                for name in ("control.html","settings.html","monitor.html","index.html","price.html"):
                    page.goto(base+"/"+name)
                    page.wait_for_timeout(400)
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"),name
                    if name=="settings.html":
                        page.locator("#presetDeepSeek").click()
                        page.locator("#DEEPSEEK_API_KEY").fill("local-browser-fixture")
                        page.locator("#saveSearch").click()
                        page.locator("#settingsMessage").filter(has_text="已保存").wait_for()
                        assert page.locator("#DEEPSEEK_API_KEY").input_value()==""
                        assert page.locator("#tavilyKeyRow").is_hidden()
                        assert page.locator("#openrouterKeyRow").is_hidden()
                        page.locator("#DEEPSEEK_CLOUD_BUDGET").fill("3.50")
                        page.locator("#DEEPSEEK_LOCAL_BUDGET").fill("0.50")
                        page.locator("#saveSearch").click()
                        page.locator("#settingsMessage").filter(has_text="已保存").wait_for()
                        page.locator("#mailQQ").click()
                        page.locator("#SMTP_PASSWORD").fill("fixture-only")
                        page.locator("#saveMail").click()
                        page.locator("#mailMessage").filter(has_text="已保存已填写项").wait_for()
                        assert page.locator("#mailReadiness").get_by_text("收件邮箱").is_visible()
                        page.locator("#SMTP_USERNAME").fill("fixture@example.org")
                        page.locator("#sameEmail").click()
                        page.locator("#saveMail").click()
                        page.locator("#mailBadge").filter(has_text="已保存 · 可测试").wait_for()
                        page.reload()
                        page.locator("#mailBadge").filter(has_text="已保存 · 可测试").wait_for()
                        assert page.locator("#SMTP_PASSWORD").input_value()==""
                        assert page.locator("#DEEPSEEK_CLOUD_BUDGET").input_value()=="3.50"
                        assert page.locator("#mailReadiness .complete").count()==4
                    if name=="monitor.html":
                        page.locator("#tabProducts").click()
                        assert page.locator("#productConfig").is_visible()
                        page.locator("#tabTasks").click()
                    page.screenshot(path=str(screenshots/(name+".png")),full_page=True)
                write_json(Path(d)/"cloud/catalog.json",{"items":[],"updated_at":None,"last_attempt":{"at":"2026-12-21T14:05+08:00","status":"failed","message":"DeepSeek HTTP 401：API Key 无效。","usage":{}}})
                page.goto(base+"/control.html")
                page.locator("#searchDiagnostic").filter(has_text="HTTP 401").wait_for()
                page.goto(base+"/index.html")
                page.locator("#activityDiagnostic").filter(has_text="HTTP 401").wait_for()
                page.get_by_role("heading",name="搜索未成功").wait_for()
                page.goto(base+"/price.html")
                page.get_by_role("link",name="配置追踪商品 →").click()
                assert page.locator("#productConfig").is_visible()
                page.set_viewport_size({"width":390,"height":844})
                for name in ("control.html","settings.html","monitor.html","price.html","index.html"):
                    page.goto(base+"/"+name);page.wait_for_timeout(300)
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"),"mobile overflow "+name
                page.goto(base+"/control.html");page.wait_for_timeout(300)
                page.screenshot(path=str(screenshots/"mobile.png"),full_page=True)
                assert not errors,errors
                browser.close()
        finally:
            server.shutdown();server.server_close()
    print("Browser smoke tests passed")
if __name__=="__main__":
    main()
