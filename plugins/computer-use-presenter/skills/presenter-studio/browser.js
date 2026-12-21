function presenterBrowser(app, windowId, host) {
  let restoreBar = false
  async function state(restoring = false) {
    const windows = await host.listWindows({emit:false})
    if (!windows.some(w => w.id === windowId)) throw Error("Recording window closed")
    const ax = await app.getAXState({emit:false, disableDiffing:true})
    // 주소창에 포커스가 있을 때 문서로 표시되는 검색 아이콘은 브라우저 도구 모음에 포함
    const chrome = ax.split(/^\s*\d+ document (?![^\n]* ID: view_1011\r?$)/m)[0]
    if (!restoring && !/주소창 및 검색창|Address and search bar|주소 표시줄|Address bar|view_1012/i.test(chrome)) throw Error("Check address bar")
    const maximize = chrome.match(/^\s*(\d+) button .* (?:최대화|Maximize)(?: ID:.*)?$/mi)
    const maximized = /button .* (?:복구|이전 크기로 복원|Restore|Restore Down)(?: ID:.*)?$/mi.test(chrome)
    const bar = /toolbar .* (?:북마크|즐겨찾기|Bookmarks|Favorites)(?: bar| 모음)?(?: ID:.*)?$|toolbar .* ID: view_1025$/mi.test(chrome)
    if (restoring && !bar && !maximize && !maximized) throw Error("Incomplete browser toolbar")
    return {maximize, maximized, bar}
  }
  async function restore() {
    if (!restoreBar) return
    if (!(await state(true)).bar && !(await state(true)).bar) await app.pressKey("Ctrl+Shift+b")
    if (!(await state(true)).bar && !(await state(true)).bar) throw Error("Check bookmark bar restoration")
    restoreBar = false
  }
  async function prepare() {
    let s = await state()
    if (s.maximize && !s.maximized) {
      await app.click(Number(s.maximize[1]))
      s = await state()
    }
    if (!s.maximized) throw Error("Verify maximized window")
    if (s.bar) {
      restoreBar = true
      try {
        await app.pressKey("Ctrl+Shift+b")
        await verify()
      } catch (error) {
        await restore()
        throw error
      }
    }
  }
  async function verify() {
    const s = await state()
    if (!s.maximized || s.bar) throw Error("Check browser layout before capture")
  }
  return {prepare, verify, restore}
}
