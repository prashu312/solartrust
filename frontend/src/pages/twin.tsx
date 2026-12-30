import { useQuery } from '@tanstack/react-query'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { type ReactNode, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { api, type J } from '../api'
import { SRC, useApp } from '../state'
import { useColors } from '../theme'
import { Err, Loading, NumField, Panel, Slide, Stat, Stats, Table, Title, XY } from '../ui'
import { money, num, signed } from '../util'

type In = 'ground' | 'nasa' | 'nsrdb' | 'manual'
const ROWS = 24, COLS = 30
const heat = (t: number) => { const x = Math.min(1, Math.max(0, (t - 10) / 60)); return new THREE.Color().setHSL(.62 - .62 * x, .75, .5) }

function Controls({ reset }: { reset: number }) {
  const { camera, gl, invalidate } = useThree(), c = useRef<OrbitControls | null>(null)
  useEffect(() => { const o = new OrbitControls(camera, gl.domElement); o.maxPolarAngle = Math.PI / 2.05; o.minDistance = 12; o.maxDistance = 190; o.addEventListener('change', () => invalidate()); c.current = o; return () => o.dispose() }, [camera, gl, invalidate])
  useEffect(() => { camera.position.set(62, 40, 78); c.current?.target.set(0, 0, 0); c.current?.update(); invalidate() }, [reset, camera, invalidate])
  useFrame(() => { c.current?.update() })
  return null
}

function Array3D({ tilt, azimuth, cell, dirt, shade, onRow, picked, thermal }: { tilt: number; azimuth: number; cell: number | null; dirt: number; shade: number; onRow: (r: number) => void; picked: number; thermal: boolean }) {
  const mesh = useRef<THREE.InstancedMesh>(null), inv = useThree((s) => s.invalidate)
  useLayoutEffect(() => {
    const m = mesh.current!, o = new THREE.Object3D(), pv = new THREE.Color('#16335c'), dust = new THREE.Color('#a08a63'), dark = new THREE.Color('#0a0f18')
    for (let r = 0; r < ROWS; r++) for (let k = 0; k < COLS; k++) {
      const i = r * COLS + k
      o.position.set((k - COLS / 2 + .5) * 2.05, 1.35 + Math.sin(tilt * Math.PI / 180) * .8, (r - ROWS / 2 + .5) * 4.2)
      o.rotation.set(tilt * Math.PI / 180, 0, 0)
      o.updateMatrix()
      m.setMatrixAt(i, o.matrix)
      const col = thermal && cell != null ? heat(cell) : pv.clone().lerp(dust, Math.min(1, dirt / 40))
      if (k / COLS < shade / 100) col.lerp(dark, .75)
      if (r === picked) col.lerp(new THREE.Color('#ffd166'), .35)
      m.setColorAt(i, col)
    }
    m.instanceMatrix.needsUpdate = true
    if (m.instanceColor) m.instanceColor.needsUpdate = true
    inv()
  }, [tilt, cell, dirt, shade, picked, thermal, inv])
  return <group rotation={[0, (180 - azimuth) * Math.PI / 180, 0]}><instancedMesh ref={mesh} args={[undefined, undefined, ROWS * COLS]} castShadow receiveShadow onClick={(e) => { e.stopPropagation(); if (e.instanceId != null) onRow(Math.floor(e.instanceId / COLS)) }}><boxGeometry args={[1.95, .06, 3.2]} /><meshStandardMaterial roughness={.35} metalness={.25} /></instancedMesh>
    {Array.from({ length: ROWS }, (_, r) => <mesh key={r} position={[COLS * 1.025 + 2, .7, (r - ROWS / 2 + .5) * 4.2]} castShadow onClick={(e) => { e.stopPropagation(); onRow(r) }}><boxGeometry args={[.7, 1.4, .5]} /><meshStandardMaterial color={r === picked ? '#ffb627' : '#dfe5ea'} /></mesh>)}</group>
}

function Scene({ d, dirt, shade, reset, onRow, picked, thermal }: { d: J; dirt: number; shade: number; reset: number; onRow: (r: number) => void; picked: number; thermal: boolean }) {
  const el = d.now.elevation, az = d.now.sun_azimuth, up = el > 0, a = el * Math.PI / 180, b = az * Math.PI / 180, p: [number, number, number] = [Math.cos(a) * Math.sin(b) * 95, Math.sin(a) * 95, -Math.cos(a) * Math.cos(b) * 95]
  const ray = useMemo(() => new THREE.ArrowHelper(new THREE.Vector3(...p).negate().normalize(), new THREE.Vector3(...p).multiplyScalar(.62), 24, '#ffb627', 5, 2.4), [p[0], p[1], p[2]]) // eslint-disable-line react-hooks/exhaustive-deps
  return <><color attach="background" args={[up ? '#bcd7ee' : '#0b1526']} /><ambientLight intensity={up ? .75 : .35} /><hemisphereLight args={['#dfeeff', '#7a7258', up ? .6 : .2]} />
    <directionalLight position={up ? p : [30, 60, 30]} intensity={up ? .6 + 2.4 * Math.min(1, (d.now.poa ?? 0) / 1000) : .15} castShadow={up} shadow-mapSize={[2048, 2048]} shadow-camera-left={-75} shadow-camera-right={75} shadow-camera-top={75} shadow-camera-bottom={-75} shadow-camera-far={260} />
    {up && <><mesh position={p}><sphereGeometry args={[4, 24, 24]} /><meshBasicMaterial color="#ffc93c" /></mesh><primitive object={ray} /></>}
    <mesh rotation={[-Math.PI / 2, 0, 0]} receiveShadow><planeGeometry args={[400, 400]} /><meshStandardMaterial color={up ? '#a8a27e' : '#3a3f3a'} /></mesh>
    <mesh position={[0, .05, -72]} rotation={[-Math.PI / 2, 0, 0]}><coneGeometry args={[2, 6, 3]} /><meshBasicMaterial color="#b91c1c" /></mesh>
    <Array3D tilt={d.plant.tilt} azimuth={d.plant.azimuth} cell={d.now.cell_temp_c} dirt={dirt} shade={shade} onRow={onRow} picked={picked} thermal={thermal} /><Controls reset={reset} /></>
}

function Flat({ d }: { d: J }) {
  const t = d.plant.tilt * Math.PI / 180, e = d.now.elevation, r = 130, a = Math.max(e, 0) * Math.PI / 180, morning = d.now.sun_azimuth < 180
  return <svg viewBox="0 0 520 300" className="flat" role="img" aria-label={`Side view: panels at ${num(d.plant.tilt)} degrees, sun ${num(e)} degrees high`}><rect width="520" height="300" fill={e > 0 ? '#d6e7f5' : '#0b1526'} /><rect y="240" width="520" height="60" fill="#a8a27e" />{[0, 1, 2, 3].map((i) => <g key={i} transform={`translate(${90 + i * 105} 236)`}><line x2={-62 * Math.cos(t)} y2={-62 * Math.sin(t)} stroke="#16335c" strokeWidth="7" /><line x1={-31 * Math.cos(t)} y1={-31 * Math.sin(t)} x2={-31 * Math.cos(t)} y2="4" stroke="#475569" strokeWidth="3" /></g>)}
    {e > 0 && <><circle cx={260 + (morning ? 1 : -1) * Math.cos(a) * r * 1.6} cy={240 - Math.sin(a) * r * 1.45} r="16" fill="#ffb627" /><text x="14" y="26" fontSize="15" fill="#14202e">Sun {num(e, 1)}° high, azimuth {num(d.now.sun_azimuth)}°</text></>}</svg>
}
const webgl = () => { try { return !!document.createElement('canvas').getContext('webgl2') } catch { return false } }

export function Twin() {
  const { plant } = useApp(), c = useColors(), has = plant?.hourly
  const [src, setSrc] = useState<In>('nsrdb'), [day, setDay] = useState('2019-06-15'), [hour, setHour] = useState(12), [m, setM] = useState({ tilt: null as number | null, azimuth: null as number | null, capacity_pct: 0, irradiance_pct: 0, temperature_c: 0, wind_pct: 0, soiling_pct: 0, shading_pct: 0, degradation_pct: 0, module_power_pct: 0, inverter_efficiency: null as number | null })
  const [man, setMan] = useState({ ghi: 850, temp_c: 28, wind_ms: 2 }), [flat, setFlat] = useState(() => !webgl()), [reset, setReset] = useState(0), [row, setRow] = useState(-1), [thermal, setThermal] = useState(false), [side, setSide] = useState(false)
  const s = has ? src : 'manual', body = { plant_id: plant?.id, at: `${day}T${String(hour).padStart(2, '0')}:00`, source: s, changes: m, ...(s === 'manual' ? { manual: man } : {}) }
  const [late, setLate] = useState(JSON.stringify(body)), now = JSON.stringify(body)
  useEffect(() => { const t = setTimeout(() => setLate(now), 120); return () => clearTimeout(t) }, [now])
  const q = useQuery<J, Error>({ queryKey: ['twin', late], enabled: !!plant, queryFn: () => api('/digital-twin', { body: JSON.parse(late) }), placeholderData: (p: J) => p }), d = q.data
  const set = (k: keyof typeof m) => (v: number) => setM({ ...m, [k]: v }), clear = () => setM({ tilt: null, azimuth: null, capacity_pct: 0, irradiance_pct: 0, temperature_c: 0, wind_pct: 0, soiling_pct: 0, shading_pct: 0, degradation_pct: 0, module_power_pct: 0, inverter_efficiency: null })
  if (!plant) return null
  const show = (v: number | null | undefined, u: string, g = 1): ReactNode => v == null ? 'No input' : `${num(v, g)} ${u}`
  return <><Title title="Interactive digital twin" right={<><button onClick={clear}>Reset changes</button><button onClick={() => setReset(reset + 1)}>Reset camera</button></>}>Every slider reruns the photovoltaic equations on the server.</Title>
    <div className="twin"><div className="stack"><Panel right={<><label className="check"><input type="checkbox" checked={flat} onChange={(e) => setFlat(e.target.checked)} /> Simple 2D view</label><label className="check"><input type="checkbox" checked={thermal} onChange={(e) => setThermal(e.target.checked)} /> Colour by temperature</label><label className="check"><input type="checkbox" checked={side} onChange={(e) => setSide(e.target.checked)} /> Side by side</label></>} title={d ? `${d.at.slice(0, 10)}, ${d.at.slice(11, 16)}` : 'Loading'} note={d?.note}>
      {!d ? q.isError ? <Err e={q.error} /> : <Loading /> : flat ? <Flat d={d} /> : <div className={side ? 'scenes' : ''}>{(side ? [{ ...d, now: d.baseline_now, plant: { ...d.plant, tilt: plant.tilt, azimuth: plant.azimuth } }, d] : [d]).map((x: J, i: number) => <div key={i}><div className="scene"><Canvas shadows frameloop="demand" dpr={[1, 1.75]} camera={{ fov: 42, position: [62, 40, 78], far: 600 }} aria-label="Three-dimensional view of the solar array. Drag to rotate, scroll to zoom."><Scene d={x} dirt={i || !side ? m.soiling_pct : 0} shade={i || !side ? m.shading_pct : 0} reset={reset} onRow={setRow} picked={row} thermal={thermal} /></Canvas></div>{side && <p><b>{i ? 'With changes' : 'As built'}</b>: {show(x.now.ac_kw, 'kW')}</p>}</div>)}</div>}
      {q.isError && d && <Err e={q.error} />}
      <p>{row < 0 ? 'Select a row or an inverter for details. The red marker points north.' : `Row ${row + 1} of ${ROWS} with its inverter: ${plant.hourly ? '120 modules, 37.2 kWp, one ABB TRIO-27.6' : 'schematic'}. Its share of the current output would be ${show(d?.now.ac_kw == null ? null : d.now.ac_kw / ROWS, 'kW')}, if all rows perform equally.`}</p></Panel>
      {d && <><Stats><Stat label="AC power" value={show(d.now.ac_kw, 'kW')} sub={`As built ${show(d.baseline_now.ac_kw, 'kW')}${d.measured_now != null ? `, measured ${num(d.measured_now, 1)} kW` : ''}`} /><Stat label="DC power" value={show(d.now.dc_kw, 'kW')} sub={d.now.clipped ? 'Inverters at their limit' : 'Inverters below their limit'} /><Stat label="Sunlight on panels" value={show(d.now.poa, 'W/m²', 0)} sub={`After dirt and shade ${show(d.now.poa_after_dirt_and_shade, 'W/m²', 0)}`} /><Stat label="Cell temperature" value={show(d.now.cell_temp_c, '°C')} sub={`Air ${show(d.now.temp_c, '°C')}`} />
        <Stat label="Lost to heat" value={show(d.now.thermal_loss_kw, 'kW')} sub="Negative means a gain in cold weather" /><Stat label="Lost to dirt and shade" value={show(d.now.dirt_and_shade_loss_kw, 'kW')} /><Stat label="Sun position" value={`${num(d.now.elevation, 1)}° high`} sub={`Azimuth ${num(d.now.sun_azimuth, 1)}°`} /><Stat label="This day" value={`${num(d.energy.changed_kwh)} kWh`} sub={`${signed(d.energy.difference_kwh)} kWh, ${money(d.energy.value_difference, d.energy.currency)}`} /></Stats>
        <Panel title="Through the day"><XY x={d.day.hours} unit="kW" height={260} label="Power through the day, as built and with changes" name="twin-day" series={[...(d.day.measured ? [{ name: 'Measured', data: d.day.measured, width: 3 }] : []), { name: 'As built', data: d.day.baseline, color: c.nsrdb, dash: 'dashed' as const }, { name: 'With changes', data: d.day.changed, color: c.nasa }]} onPick={setHour} /></Panel></>}</div>
      <div className="stack"><Panel title="Weather"><label>Input<select value={s} disabled={!has} onChange={(e) => setSrc(e.target.value as In)}>{has && (['ground', 'nasa', 'nsrdb'] as const).map((x) => <option key={x} value={x}>{SRC[x]}</option>)}<option value="manual">Enter my own</option></select></label><label>Date<input type="date" value={day} min={s === 'manual' ? undefined : '2019-01-01'} max={s === 'manual' ? undefined : '2023-10-31'} onChange={(e) => e.target.value && setDay(e.target.value)} /></label><Slide label="Hour of the day" value={hour} set={setHour} min={0} max={23} />
        {s === 'manual' ? <div className="fields"><NumField label="Horizontal sunlight" unit="W/m²" value={man.ghi} min={0} max={1500} set={(v) => setMan({ ...man, ghi: Number(v) })} /><NumField label="Air" unit="°C" value={man.temp_c} set={(v) => setMan({ ...man, temp_c: Number(v) })} /><NumField label="Wind" unit="m/s" value={man.wind_ms} min={0} set={(v) => setMan({ ...man, wind_ms: Number(v) })} /></div>
          : <><Slide label="Sunlight change" value={m.irradiance_pct} set={set('irradiance_pct')} min={-80} max={30} unit="%" /><Slide label="Temperature change" value={m.temperature_c} set={set('temperature_c')} min={-15} max={20} unit="°C" /><Slide label="Wind change" value={m.wind_pct} set={set('wind_pct')} min={-100} max={200} unit="%" /></>}</Panel>
        <Panel title="Plant"><Slide label="Tilt" value={m.tilt ?? plant.tilt} set={set('tilt')} min={0} max={60} unit="°" /><Slide label="Azimuth" value={m.azimuth ?? plant.azimuth} set={set('azimuth')} min={90} max={270} unit="°" /><Slide label="Installed capacity" value={m.capacity_pct} set={set('capacity_pct')} min={-50} max={100} unit="%" /><Slide label="Module power rating" value={m.module_power_pct} set={set('module_power_pct')} min={-20} max={40} unit="%" /><Slide label="Inverter efficiency" value={(m.inverter_efficiency ?? .96) * 100} set={(v) => set('inverter_efficiency')(v / 100)} min={85} max={99} step={.5} unit="%" /></Panel>
        <Panel title="Condition"><Slide label="Dust loss" value={m.soiling_pct} set={set('soiling_pct')} min={0} max={50} unit="%" /><Slide label="Shaded share" value={m.shading_pct} set={set('shading_pct')} min={0} max={100} unit="%" /><Slide label="Module ageing" value={m.degradation_pct} set={set('degradation_pct')} min={0} max={40} unit="%" /><p className="note">Shading is treated as a uniform loss of light. Real shading can cost more because cells are wired in series.</p></Panel></div></div>
    {d && <Panel title="Effect on this hour"><Table head={['', 'As built', 'With changes']} num={[1, 2]} rows={([['Sunlight on panels, W/m²', 'poa'], ['Cell temperature, °C', 'cell_temp_c'], ['DC power, kW', 'dc_kw'], ['AC power, kW', 'ac_kw']] as const).map(([n, k]) => [n, show(d.baseline_now[k], ''), show(d.now[k], '')])} /></Panel>}</>
}
