import { execFileSync } from 'child_process'
import { writeFileSync } from 'fs'
const APP = 'org.mcos.launcher', HOME = `/data/data/${APP}/files/minecraft`
export default async function (page, t) {
  await t.see('No packs yet')
  await t.shot('start')
  if (t.device) {
    // (a stand-in account: enough for the title screen and single player)
    writeFileSync('/tmp/Alex.json', JSON.stringify({ accessToken: 'test', clientToken: '0', profileId: '00000000000040008000000000000001', username: 'Alex', isMicrosoft: true, msaRefreshToken: '0', expiresAt: 9999999999999, xuid: '0' }))
    const own = t.adb('shell', 'stat', '-c', '%U', `/data/data/${APP}/files`).trim()
    t.adb('push', '/tmp/Alex.json', '/data/local/tmp/Alex.json')
    t.adb('shell', `mkdir -p /data/data/${APP}/accounts && cp /data/local/tmp/Alex.json /data/data/${APP}/accounts/ && chown -R ${own}:${own} /data/data/${APP}/accounts && restorecon -R /data/data/${APP}/accounts`)
    await page.evaluate(() => __event('resume', null))
  } else {
    await t.tap('Sign in with Microsoft')
    await t.tap('Sign in with Microsoft')
  }
  await t.tap('Account')
  await t.see('Alex')
  await t.shot('account')
  await t.tap('Get packs')
  await t.see('Survival')
  await page.locator('.badge .face').first().waitFor()
  await t.shot('get-packs')
  await t.tap('Make your own')
  await page.getByRole('button', { name: 'Fabric', exact: true }).waitFor({ timeout: 60000 })
  await t.shot('make-your-own')
  await t.back()
  await t.tap('Survival')
  await t.tap('Get')
  await t.sleep(2500)
  await t.shot('getting')
  await page.getByText('Memory for the game').waitFor({ timeout: 420000 })
  await t.shot('pack')
  await t.tap('Mods')
  await t.see('AppleSkin')
  t.ok(!await page.getByText('Sodium', { exact: true }).count(), 'Sodium has no business on a phone')
  await page.getByRole('switch', { name: 'AppleSkin' }).click()
  await t.shot('mods')
  await t.tap('Add mods')
  await page.getByPlaceholder('Search mods').fill('zoomify')
  await page.getByText(/^Zoomify/).last().click()
  await t.tap('Add')
  await t.see(/^Added/, 60000)
  await t.shot('add-mods')
  await t.back()
  await t.see(/^Zoomify/)
  await t.back()
  await t.see('Memory for the game')
  // (the emulator's OpenGL ES stops answering while Minecraft loads: its own pipe to the PC, not something a phone has)
  await t.tap('Graphics')
  await t.shot('graphics')
  await t.tap('Vulkan')
  await t.see('Vulkan')
  if (t.device) {
    // the game writes down what its threads are doing, for when it hangs
    execFileSync('sh', ['-c', 'mkdir -p /tmp/stacks && javac --release 17 -d /tmp/stacks "$0/Stacks.java" && cp "$0/fabric.mod.json" /tmp/stacks/ && jar cf /tmp/stacks.jar -C /tmp/stacks .', new URL('stacks', import.meta.url).pathname], { stdio: 'inherit' })
    t.adb('push', '/tmp/stacks.jar', '/data/local/tmp/stacks.jar')
    const mods = t.adb('shell', `find /data/data/${APP} /storage/emulated/0/Android/data/${APP} -type d -name mods 2>/dev/null || true`).trim().split('\n')
    console.log('mods: ' + mods)
    for (const m of mods) t.adb('shell', `cp /data/local/tmp/stacks.jar '${m.trim()}/' && chown $(stat -c %U:%G '${m.trim()}') '${m.trim()}/stacks.jar' && restorecon '${m.trim()}/stacks.jar'`)
  }
  await t.tap('Play')
  if (!t.device) {
    await t.see('Downloading Minecraft…')
    await t.shot('starting')
    return
  }
  await t.sleep(15000)
  await t.shot('starting')
  // the real game: its own log says when it's on the title screen
  const log = () => { try { return t.adb('shell', `cat /data/data/${APP}/files/minecraft/latestlog.txt /data/data/${APP}/files/minecraft/mcos-exit.json 2>/dev/null`) } catch (e) { return String(e.stdout || '') } }
  let said = '', quiet = 0
  for (let i = 0; i < 100; i++) {
    await t.sleep(6000)
    const now = log()
    quiet = now && now === said ? quiet + 1 : 0
    said = now
    if (quiet === 30) break      // (three minutes without a word)
    if (i % 15 === 14) await t.shot('loading')
    if (/Sound engine started|textures\/atlas\/gui/.test(said) || /"code"/.test(said)) break
  }
  await t.sleep(25000)
  await t.shot('minecraft')
  console.log('The game said:\n' + said.slice(-6000))
  if (!/Sound engine started|textures\/atlas\/gui/.test(said)) {
    const ask = (...a) => { try { return t.adb('shell', ...a) } catch (e) { return String(e.stdout || e) } }
    console.log(ask(`head -3 /proc/meminfo; top -b -n 1 -H -m 8`))
    const pid = ask(`pidof ${APP}:game`).trim()
    console.log('LOGCAT ' + pid)
    const cat = ask(`logcat -d --pid=${pid || 1}`).split('\n').filter(l => !/jrelog|avc:/.test(l))
    console.log([...cat.slice(0, 120), '…', ...cat.slice(-60)].map(l => l.slice(0, 220)).join('\n'))
    console.log(ask(`logcat -d | grep -iE "goldfish|emugl|EGL|lowmemory|gralloc" | tail -40`))
    console.log('PERF ' + ask(`cd /data/local/tmp && simpleperf record -e cpu-clock -g -p ${pid} --duration 3 -o p.data 2>&1 | tail -3; simpleperf report -i p.data -g caller --comms 'Render thread' 2>&1 | head -120`))
    console.log(ask(`for i in 1 2 3 4 5 6 7 8; do for t in /proc/${pid}/task/*; do grep -q "Render thread" $t/comm && { cat $t/syscall $t/wchan; echo; }; done; done`))
    for (let i = 0; i < 2; i++) {
      const all = ask(`cat ${HOME}/stacks.txt`)
      writeFileSync(`screens/stacks${i}.txt`, all)
      console.log('STACK ' + (all.split('\n\n').find(x => x.startsWith('"Render thread"')) || all).slice(0, 6000))
      await t.sleep(6000)
    }
  }
  t.ok(/Sound engine started|textures\/atlas\/gui/.test(said) && !/"code"/.test(log()), 'Minecraft didn’t get to its title screen')
}
