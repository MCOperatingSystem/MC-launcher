import { execFileSync } from 'child_process'
import { readFileSync, writeFileSync } from 'fs'
const APP = 'org.mcos.launcher'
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
    if (process.env.TRY === 'patched') {
      // the emulator's glGetError never says "no more errors", and MobileGlues waits for that: in the installed copy, it asks once
      const lib = t.adb('shell', `ls /data/app/*/${APP}*/lib/x86_64/libmobileglues.so /data/app/${APP}*/lib/x86_64/libmobileglues.so 2>/dev/null || true`).trim().split('\n')[0].trim()
      t.adb('pull', lib, '/tmp/mg.so')
      const b = readFileSync('/tmp/mg.so')
      let n = 0
      for (let i = 0; (i = b.indexOf(Buffer.from([0x85, 0xc0, 0x75, 0xf6]), i)) >= 0; i += 4) if (b[i - 6] === 0xff && b[i - 5] === 0x15) { b[i + 2] = b[i + 3] = 0x90; n++ }
      t.ok(n === 3, `MobileGlues has ${n} of these places`)
      writeFileSync('/tmp/mg.so', b)
      t.adb('push', '/tmp/mg.so', lib)
      console.log(t.adb('shell', `ls -lZ ${lib}`))
    }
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
    quiet = now === said ? quiet + 1 : 0
    said = now
    if (quiet === 30) break      // (three minutes without a word)
    if (i % 15 === 14) await t.shot('loading')
    if (/Sound engine started|textures\/atlas\/gui/.test(said) || /"code"/.test(said)) break
  }
  await t.sleep(25000)
  await t.shot('minecraft')
  console.log('The game said:\n' + said.slice(-6000))
  if (!/Sound engine started|textures\/atlas\/gui/.test(said)) {
    // what its busiest thread is doing
    const ask = (...a) => { try { return t.adb('shell', ...a) } catch (e) { return String(e.stdout || e) } }
    const pid = ask(`pidof ${APP}:game`).trim(), top = ask(`head -3 /proc/meminfo; top -b -n 1 -H -m 8 -p ${pid}`)
    console.log(top)
    const tid = (top.match(/^ *(\d+) .* R +[\d.]+/m) || [])[1]
    ask('setenforce 0')
    for (let i = 0; i < 4; i++) {
      const native = ask(`debuggerd -b ${pid}`)
      writeFileSync(`screens/stacks${i}.txt`, native)
      console.log(`NATIVE ${tid} ` + (native.split('\n\n').find(x => x.includes(`sysTid=${tid}\n`)) || native.slice(0, 500)).slice(0, 5000))
      await t.sleep(700)
    }
    console.log(ask(`cd /data/local/tmp && simpleperf record -p ${pid} -o p.data --duration 4 >/dev/null 2>&1; simpleperf report -i p.data --sort comm,dso,symbol 2>&1 | head -40`))
  }
  t.ok(/Sound engine started|textures\/atlas\/gui/.test(said) && !/"code"/.test(log()), 'Minecraft didn’t get to its title screen')
}
