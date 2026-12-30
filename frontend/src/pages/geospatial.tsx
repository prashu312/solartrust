import 'maplibre-gl/dist/maplibre-gl.css'
import * as maplibregl from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { feature } from 'topojson-client'
import land from 'world-atlas/land-50m.json'
import type { J } from '../api'
import { useApp } from '../state'
import { useColors, useTheme } from '../theme'
import { FileButton, Load, NumField, Panel, Table, Title, useApi, XY } from '../ui'
import { num } from '../util'

maplibregl.setWorkerUrl(workerUrl)

export function Geospatial() {
  const { plant, plants, start, end } = useApp(), theme = useTheme(), c = useColors(), nav = useNavigate(), box = useRef<HTMLDivElement>(null), map = useRef<maplibregl.Map | null>(null), pin = useRef<maplibregl.Marker | null>(null)
  const [streets, setStreets] = useState(false), [pick, setPick] = useState<[number, number] | null>(null), [lat, setLat] = useState(''), [lon, setLon] = useState(''), [noGl, setNoGl] = useState(false), [q, setQ] = useState('')
  const g = useApi(plant ? `/geospatial?plant_id=${plant.id}&start=${start}&end=${end}` : null, { keep: true }), prov = useApi(plant ? `/integrations?plant_id=${plant.id}` : null)
  const shapes = useMemo(() => feature(land as J, (land as J).objects.land) as J, [])
  useEffect(() => {
    if (!box.current || !plant) return
    let m: maplibregl.Map
    try {
      m = new maplibregl.Map({ container: box.current, center: [plant.longitude, plant.latitude], zoom: 7.2, attributionControl: { compact: false }, style: { version: 8, sources: { land: { type: 'geojson', data: shapes, attribution: 'Land outline: Natural Earth' }, osm: { type: 'raster', tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'], tileSize: 256, attribution: '© OpenStreetMap contributors' } },
        layers: [{ id: 'sea', type: 'background', paint: { 'background-color': theme === 'dark' ? '#0b1a30' : '#cfe0ee' } }, { id: 'land', type: 'fill', source: 'land', paint: { 'fill-color': theme === 'dark' ? '#22344f' : '#f3f1ea', 'fill-outline-color': theme === 'dark' ? '#4b6285' : '#9aa7b4' } }, { id: 'osm', type: 'raster', source: 'osm', layout: { visibility: streets ? 'visible' : 'none' } }] } })
    } catch { queueMicrotask(() => setNoGl(true)); return }
    map.current = m
    m.addControl(new maplibregl.NavigationControl(), 'top-right')
    m.addControl(new maplibregl.ScaleControl())
    for (const p of plants.filter((x) => !x.archived)) new maplibregl.Marker({ color: p.id === plant.id ? '#d97706' : '#64748b' }).setLngLat([p.longitude, p.latitude]).setPopup(new maplibregl.Popup().setText(`${p.name}, ${num(p.dc_kwp, 1)} kWp`)).addTo(m)
    m.on('click', (e) => { const x: [number, number] = [Number(e.lngLat.lat.toFixed(5)), Number(e.lngLat.wrap().lng.toFixed(5))]; setPick(x); setLat(String(x[0])); setLon(String(x[1])) })
    return () => { m.remove(); map.current = null; pin.current = null }
  }, [plant, plants, theme, shapes, streets])
  const cells = g.data?.cells as J[] | undefined
  useEffect(() => {
    const m = map.current
    if (!m || !cells?.length) return
    const add = () => cells.forEach((x, i) => {
      if (m.getSource(`c${i}`)) return
      const w = (x.width_deg ?? x.size_deg) / 2, h = x.size_deg / 2, r = [[-w, -h], [w, -h], [w, h], [-w, h], [-w, -h]].map(([a, b]) => [x.longitude + a, x.latitude + b]), col = i === 0 ? c.nsrdb : c.nasa
      m.addSource(`c${i}`, { type: 'geojson', data: { type: 'Feature', properties: {}, geometry: { type: 'Polygon', coordinates: [r] } } })
      m.addLayer({ id: `cf${i}`, type: 'fill', source: `c${i}`, paint: { 'fill-color': col, 'fill-opacity': i === 0 ? .35 : .1 } })
      m.addLayer({ id: `cl${i}`, type: 'line', source: `c${i}`, paint: { 'line-color': col, 'line-width': 2, 'line-dasharray': i === 2 ? [2, 2] : [1, 0] } })
    })
    if (m.isStyleLoaded()) add()
    m.on('load', add)
    return () => { m.off('load', add) }
  }, [cells, c, theme, streets, plant])
  useEffect(() => { const m = map.current; pin.current?.remove(); if (m && pick) { pin.current = new maplibregl.Marker({ color: '#7c3aed' }).setLngLat([pick[1], pick[0]]).addTo(m) } }, [pick, theme, streets])
  const goTo = (a: number, b: number) => { setPick([a, b]); map.current?.flyTo({ center: [b, a], zoom: 8, animate: !matchMedia('(prefers-reduced-motion: reduce)').matches }) }
  const found = plants.filter((p) => q.length > 1 && p.name.toLowerCase().includes(q.toLowerCase()))
  const km = (a: number, b: number, x: number, y: number) => { const r = Math.PI / 180, h = Math.sin((x - a) * r / 2) ** 2 + Math.cos(a * r) * Math.cos(x * r) * Math.sin((y - b) * r / 2) ** 2; return 12742 * Math.asin(Math.sqrt(h)) }
  return <><Title title="Geospatial intelligence">Where the plant is, which satellite cells describe it, and how the sources differ there.</Title>
    <div className="two wide-left"><Panel title="Map" right={<label className="check"><input type="checkbox" checked={streets} onChange={(e) => setStreets(e.target.checked)} /> Street map (needs internet)</label>} note="The land outline works offline. Select any point to choose a location.">{noGl ? <p className="banner warn">This browser cannot draw the map (WebGL is off). Coordinates and tables below still work.</p> : <div ref={box} className="map" role="application" aria-label="Map with plants and satellite cells" />}</Panel>
      <div className="stack"><Panel title="Find a location"><label>Search your plants<input value={q} onChange={(e) => setQ(e.target.value)} /></label>{found.map((p) => <button key={p.id} className="link" onClick={() => goTo(p.latitude, p.longitude)}>{p.name}</button>)}
        <form className="row" onSubmit={(e) => { e.preventDefault(); if (Math.abs(Number(lat)) <= 90 && Math.abs(Number(lon)) <= 180) goTo(Number(lat), Number(lon)) }}><NumField label="Latitude" value={lat} set={setLat} min={-90} max={90} width={120} /><NumField label="Longitude" value={lon} set={setLon} min={-180} max={180} width={120} /><button>Go</button></form>
        {pick && plant && <><p>Selected {pick[0]}, {pick[1]}: {num(km(plant.latitude, plant.longitude, pick[0], pick[1]))} km from {plant.name}.</p><button className="primary" onClick={() => void nav(`/plants?lat=${pick[0]}&lon=${pick[1]}`)}>Register a plant here</button></>}</Panel>
        <Panel title="Satellite cells at this plant"><Load q={g}>{(d: J) => <Table empty="Cell positions are documented only for the verified research case." head={['Source', 'Cell size', 'Distance to centre']} rows={d.cells.map((x: J) => [x.source, x.resolution, `${num(x.distance_km, 1)} km`])} />}</Load></Panel></div></div>
    <Load q={g}>{(d: J) => !d.comparison ? <Panel title="Source comparison"><p>{d.reason}</p></Panel> : <><Panel title="Horizontal sunlight, daily average" note="NASA and NSRDB both give horizontal values here, so they can be compared directly. The ground sensor is tilted and is not shown."><XY x={d.comparison.labels} zoom unit="kWh/m² a day" digits={2} height={280} label="NASA and NSRDB horizontal irradiation" name="horizontal-sunlight" series={[{ name: 'NASA horizontal', data: d.comparison.irradiance['NASA horizontal'], color: c.nasa, dash: 'dotted' }, { name: 'NSRDB horizontal', data: d.comparison.irradiance['NSRDB horizontal'], color: c.nsrdb }]} /></Panel>
      <div className="two even"><Panel title="Air temperature"><XY x={d.comparison.labels} unit="°C" digits={1} height={250} label="Temperature from three sources" name="temperature" series={Object.entries(d.comparison.temperature as Record<string, number[]>).map(([n, v], i) => ({ name: n, data: v, color: [c.ground, c.nasa, c.nsrdb][i], dash: (['dashed', 'dotted', 'solid'] as const)[i] }))} /></Panel>
        <Panel title="Wind speed" note="Heights differ: NASA is at 2 m, the others are not documented as 2 m."><XY x={d.comparison.labels} unit="m/s" digits={1} height={250} label="Wind from three sources" name="wind" series={Object.entries(d.comparison.wind as Record<string, number[]>).map(([n, v], i) => ({ name: n, data: v, color: [c.ground, c.nasa, c.nsrdb][i], dash: (['dashed', 'dotted', 'solid'] as const)[i] }))} /></Panel></div></>}</Load>
    {plant?.hourly && <Panel title="Download observations"><Load q={prov}>{() => <div className="row"><FileButton path="/datasets/1/export.csv?subset=complete">All hours</FileButton><FileButton path="/datasets/1/export.csv?subset=matched">Hours with every source</FileButton><FileButton path="/datasets/1/export.csv?subset=strict">Without provider-filled samples</FileButton></div>}</Load></Panel>}</>
}
