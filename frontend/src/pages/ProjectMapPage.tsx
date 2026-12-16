import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import type { Feature, LineString } from 'geojson'
import { api, type ChangeSet, type MonitorFault, type Monitoring, type FeatureCollection, type HistoryTable, type Incident, type IncidentTarget, type ImportResult, type Project, type ReferenceLayer, type RoadOptions } from '../api'
import { ChecksPanel, ExportSection, RulesDialog } from '../components/DesignPanels'
import { AssignBuildings, BuildingPanel, CablePanel, SplittersSection } from '../components/FiberPanels'
import Header from '../components/Header'
import { useAuth } from '../auth'
import AreaDeleteDialog from '../components/AreaDeleteDialog'
import AreaStatusDialog from '../components/AreaStatusDialog'
import Attachments from '../components/Attachments'
import HistoryDialog from '../components/HistoryDialog'
import { IncidentsDialog, NewIncidentDialog } from '../components/Incidents'
import OtdrDialog from '../components/OtdrDialog'
import { MonitoringPanel, OntMonitorSection, PopMonitorSection } from '../components/Monitoring'
import { ONT_LEVEL_COLORS } from '../monitoring'
import { describeChange } from '../history'
import { StatusField, StatusLegend } from '../components/StatusField'
import DocDialog from '../components/DocDialog'
import ImportDialog from '../components/ImportDialog'
import SpliceDialog from '../components/SpliceDialog'
import NetworkMap from '../components/NetworkMap'
import WfsDialog, { ReferenceLayersPanel } from '../components/WfsDialog'
import { NodePanel, RoutePanel } from '../components/SelectionPanel'
import SummaryPanel from '../components/SummaryPanel'
import Toolbar from '../components/Toolbar'
import type { BudgetReport, Cables, Checks, Coordinate, Issue, Network, NetworkSummary, NodeKind, OltPorts, OpticalPath, Selection, SplitterInfo, Tool } from '../network'
import { NODE_LABELS } from '../network'

/** Schermo stretto (tablet in verticale, smartphone): stesso limite usato nel CSS. */
const isSmallScreen = () => window.matchMedia('(max-width: 900px)').matches


/** Nodi in cui si può mettere una muffola (in una muffola no: lo è già; nell'ONT nemmeno). */
const CLOSURE_HOSTS: string[] = ['pozzetto', 'palo', 'armadio', 'pte', 'pop']
export default function ProjectMapPage() {
  const projectId = Number(useParams().id)
  const [project, setProject] = useState<Project | null>(null)
  const [buildings, setBuildings] = useState<FeatureCollection | null>(null)
  const [footprints, setFootprints] = useState<FeatureCollection | null>(null)
  const [network, setNetwork] = useState<Network | null>(null)
  const [summary, setSummary] = useState<NetworkSummary | null>(null)
  const [cables, setCables] = useState<Cables | null>(null)
  const [splitters, setSplitters] = useState<SplitterInfo[]>([])
  const [oltPorts, setOltPorts] = useState<OltPorts[]>([])
  const [opticalPath, setOpticalPath] = useState<OpticalPath | null>(null)
  const [budget, setBudget] = useState<BudgetReport | null>(null)
  const [checks, setChecks] = useState<Checks | null>(null)
  const [rulesOpen, setRulesOpen] = useState(false)
  const [rulesKey, setRulesKey] = useState(0)
  const [focus, setFocus] = useState<{ coordinates: Coordinate; key: number } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [docArea, setDocArea] = useState<Coordinate[] | null>(null)
  const [deleteArea, setDeleteArea] = useState<Coordinate[] | null>(null)
  const [statusArea, setStatusArea] = useState<Coordinate[] | null>(null)
  const [historyOpen, setHistoryOpen] = useState<{ table: HistoryTable; pk: number; label: string } | 'all' | null>(null)
  const [incidents, setIncidents] = useState<Incident[]>([])
  const [incidentsKey, setIncidentsKey] = useState(0)
  const [incidentsOpen, setIncidentsOpen] = useState(false)
  const [newIncident, setNewIncident] = useState<{ target: IncidentTarget; label: string; fiberCount?: number; coordinates?: Coordinate } | null>(null)
  const [otdrOpen, setOtdrOpen] = useState(false)
  const [otdrPoint, setOtdrPoint] = useState<Coordinate | null>(null)
  const [impactIds, setImpactIds] = useState<number[]>([])
  const [undoState, setUndoState] = useState<{ undo: ChangeSet | null; redo: ChangeSet | null }>({ undo: null, redo: null })
  const [colorBy, setColorBy] = useState<'tipo' | 'stato'>(() => (localStorage.getItem('ftth.colorBy') === 'stato' ? 'stato' : 'tipo'))
  const [docOpen, setDocOpen] = useState(false)
  const [spliceNode, setSpliceNode] = useState<number | null>(null)
  // La finestra delle giunzioni si apre con il modulo "Nuova muffola" già pronto (da "+ Metti una muffola").
  const [newClosureOnOpen, setNewClosureOnOpen] = useState(false)
  const [toast, setToast] = useState<{ kind: 'ok' | 'error'; text: string; id: number } | null>(null)

  useEffect(() => {
    if (!toast) return
    const timer = window.setTimeout(() => setToast(null), toast.kind === 'ok' ? 2500 : 6000)
    return () => window.clearTimeout(timer)
  }, [toast])
  const [importOpen, setImportOpen] = useState(false)
  const [lastImport, setLastImport] = useState<ImportResult | null>(null)
  const [tool, setTool] = useState<Tool>({ type: 'select' })
  const [selection, setSelection] = useState<Selection>(null)
  const [buildingsKey, setBuildingsKey] = useState(0)
  const [networkKey, setNetworkKey] = useState(0)
  const [wfsOpen, setWfsOpen] = useState(false)
  const { can, user } = useAuth()
  const canDraw = can('disegno')
  const canSplice = can('giunzioni')
  const [roadsAvailable, setRoadsAvailable] = useState(false)
  const [roads, setRoadsState] = useState<RoadOptions>(() => {
    try {
      return { follow: false, side: 'destra', distance: 3, ...JSON.parse(localStorage.getItem('ftth.roads') ?? '{}') }
    } catch {
      return { follow: false, side: 'destra', distance: 3 }
    }
  })
  const setRoads = (r: RoadOptions) => {
    setRoadsState(r)
    localStorage.setItem('ftth.roads', JSON.stringify(r))
  }
  useEffect(() => {
    api.mapOptions().then((o) => setRoadsAvailable(!!o.roads), () => undefined)
  }, [])
  // Su tablet e smartphone il pannello è un cassetto sopra la mappa; sul computer resta sempre aperto.
  const [panelOpen, setPanelOpen] = useState(false)
  const [referenceLayers, setReferenceLayers] = useState<ReferenceLayer[]>([])
  const [referenceKey, setReferenceKey] = useState(0)
  const view = useRef<[number, number, number, number] | null>(null)

  useEffect(() => {
    let cancelled = false
    api.referenceLayers(projectId).then(
      (l) => !cancelled && setReferenceLayers(l),
      () => undefined,
    )
    return () => {
      cancelled = true
    }
  }, [projectId, referenceKey])

  async function changeReferenceLayer(layer: ReferenceLayer, changes: { visible?: boolean; color?: string }) {
    setReferenceLayers((all) => all.map((l) => (l.id === layer.id ? { ...l, ...changes } : l)))
    // Chi non disegna può solo accendere e spegnere gli strati per sé, senza salvarli.
    if (!canDraw) return
    try {
      await api.updateReferenceLayer(projectId, layer.id, changes)
    } catch (err) {
      setToast({ kind: 'error', text: err instanceof Error ? err.message : 'Errore', id: Date.now() })
      setReferenceKey((k) => k + 1)
    }
  }

  useEffect(() => {
    let cancelled = false
    Promise.all([api.getProject(projectId), api.buildings(projectId), api.footprints(projectId)])
      .then(([p, b, f]) => {
        if (cancelled) return
        setProject(p)
        setBuildings(b)
        setFootprints(f)
      })
      .catch((err: Error) => !cancelled && setError(err.message))
    return () => {
      cancelled = true
    }
  }, [projectId, buildingsKey])

  useEffect(() => {
    let cancelled = false
    Promise.all([
      api.network(projectId),
      api.networkSummary(projectId),
      api.cables(projectId),
      api.splitters(projectId),
      api.oltPorts(projectId),
    ])
      .then(([n, s, c, sp, olt]) => {
        if (cancelled) return
        setNetwork(n)
        setSummary(s)
        setCables(c)
        setSplitters(sp)
        setOltPorts(olt)
      })
      .catch((err: Error) => !cancelled && setError(err.message))
    return () => {
      cancelled = true
    }
  }, [projectId, networkKey])

  const reloadNetwork = () => setNetworkKey((k) => k + 1)

  // Cosa annullano e ripristinano i pulsanti: si aggiorna dopo ogni modifica.
  useEffect(() => {
    let cancelled = false
    api
      .historyState(projectId)
      .then((st) => !cancelled && setUndoState(st))
      .catch(() => undefined)
    return () => {
      cancelled = true
    }
  }, [projectId, networkKey, buildingsKey])

  useEffect(() => {
    let cancelled = false
    api
      .incidents(projectId)
      .then((list) => !cancelled && setIncidents(list))
      .catch(() => undefined)
    return () => {
      cancelled = true
    }
  }, [projectId, networkKey, incidentsKey])

  async function undoRedo(redo: boolean) {
    const target = redo ? undoState.redo : undoState.undo
    if (!target) return
    try {
      await (redo ? api.redo(projectId) : api.undo(projectId))
      setToast({ kind: 'ok', text: `${redo ? 'Ripristinato' : 'Annullato'} · ${describeChange(target)}`, id: Date.now() })
    } catch (err) {
      setToast({ kind: 'error', text: err instanceof Error ? err.message : 'Errore', id: Date.now() })
    } finally {
      reloadNetwork()
      setBuildingsKey((k) => k + 1)
    }
  }
  const undoRef = useRef(undoRedo)
  useEffect(() => {
    undoRef.current = undoRedo
  })
  useEffect(() => {
    if (!canSplice) return
    const onKey = (ev: KeyboardEvent) => {
      if (!(ev.metaKey || ev.ctrlKey) || ev.altKey) return
      if ((ev.target as HTMLElement)?.closest?.('input, textarea, select, [contenteditable]')) return
      const key = ev.key.toLowerCase()
      if (key === 'z' || key === 'y') {
        ev.preventDefault()
        undoRef.current(key === 'y' || ev.shiftKey)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [canSplice])

  useEffect(() => {
    let cancelled = false
    Promise.all([api.budget(projectId), api.checks(projectId)])
      .then(([b, c]) => {
        if (cancelled) return
        setBudget(b)
        setChecks(c)
      })
      .catch((err: Error) => !cancelled && setError(err.message))
    return () => {
      cancelled = true
    }
  }, [projectId, networkKey, buildingsKey, rulesKey])

  // Edifici colorati per esito del budget ottico.
  const coloredBuildings = useMemo<FeatureCollection | null>(() => {
    if (!buildings) return null
    const status = new Map(budget?.rows.map((r) => [r.building_id, r.pte_code ? r.status : 'non assegnato']) ?? [])
    return {
      ...buildings,
      features: buildings.features.map((f) => ({
        ...f,
        properties: { ...f.properties, status: status.get(f.properties?.id) ?? 'non assegnato' },
      })),
    }
  }, [buildings, budget])

  function focusIssue(issue: Issue) {
    if (issue.target) {
      setTool({ type: 'select' })
      setSelection(issue.target)
    }
    if (issue.coordinates) setFocus({ coordinates: issue.coordinates, key: Date.now() })
  }

  const selectedBuildingId = selection?.type === 'building' ? selection.id : null
  useEffect(() => {
    if (selectedBuildingId === null) return
    let cancelled = false
    api
      .opticalPath(projectId, selectedBuildingId)
      .then((p) => !cancelled && setOpticalPath(p))
      .catch((err: Error) => !cancelled && setError(err.message))
    return () => {
      cancelled = true
      setOpticalPath(null)
    }
  }, [projectId, selectedBuildingId, networkKey, buildingsKey, rulesKey])

  // Posizione di un guasto senza punto: il nodo, o il punto a metà del cavo o della tratta.
  function incidentPosition(i: Incident): Coordinate | null {
    if (!i.target || !network) return null
    const middle = (c: number[][] | undefined): Coordinate | null => {
      if (!c?.length) return null
      const k = Math.floor(c.length / 2)
      return c.length % 2 ? [c[k][0], c[k][1]] : [(c[k - 1][0] + c[k][0]) / 2, (c[k - 1][1] + c[k][1]) / 2]
    }
    if (i.target.type === 'node') {
      const n = network.nodes.features.find((f) => f.properties.id === i.target!.id)
      return n ? (n.geometry.coordinates as Coordinate) : null
    }
    if (i.target.type === 'route') return middle(network.routes.features.find((f) => f.properties.id === i.target!.id)?.geometry.coordinates)
    return middle(cables?.features.find((f) => f.properties.id === i.target!.id)?.geometry?.coordinates)
  }
  const openIncidents = incidents.filter((i) => i.status !== 'chiuso').length

  // Monitoraggio dall'ACS: si rilegge ogni refresh_s secondi (il server tiene i dati in memoria per tutti).
  const [monitor, setMonitor] = useState<Monitoring | null>(null)
  const [monitorKey, setMonitorKey] = useState(0)
  const monitorEvery = Math.max(10, monitor?.refresh_s ?? 30) * 1000
  useEffect(() => {
    let cancelled = false
    const load = () =>
      api.monitoring(projectId).then(
        (m) => !cancelled && setMonitor(m),
        () => undefined,
      )
    void load()
    const timer = window.setInterval(() => document.visibilityState === 'visible' && void load(), monitorEvery)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [projectId, networkKey, monitorKey, monitorEvery])
  const monitorLayer = useMemo(() => {
    if (!monitor?.enabled) return null
    return {
      rings: (monitor.onts ?? []).flatMap((o) => (ONT_LEVEL_COLORS[o.level] ? [{ nodeId: o.node_id, color: ONT_LEVEL_COLORS[o.level]! }] : [])),
      faults: (monitor.faults ?? []).flatMap((f) => (f.geometry ? [f.geometry] : [])),
    }
  }, [monitor])
  function showFault(f: MonitorFault) {
    const [kind, id] = f.element.split(':')
    if (kind === 'node' || kind === 'cable') select({ type: kind, id: Number(id) })
    const g = f.geometry
    const at = !g ? null : g.type === 'Point' ? g.coordinates : g.type === 'LineString' ? g.coordinates[Math.floor(g.coordinates.length / 2)] : g.type === 'MultiLineString' ? g.coordinates[0][0] : null
    if (at) setFocus({ coordinates: at as Coordinate, key: Date.now() })
  }
  const incidentMarkers = incidents
    .filter((i) => i.status !== 'chiuso')
    .map((i) => ({ id: i.id, coordinates: i.coordinates ?? incidentPosition(i) }))
    .filter((m): m is { id: number; coordinates: Coordinate } => m.coordinates !== null)

  // Linee tratteggiate edificio → PTE assegnato.
  const drops = useMemo<FeatureCollection | null>(() => {
    if (!buildings || !network) return null
    const ptes = new Map(network.nodes.features.map((f) => [f.properties.id, f.geometry.coordinates]))
    const features: Feature<LineString>[] = []
    for (const b of buildings.features) {
      const pte = ptes.get(b.properties?.pte_node_id)
      if (pte && b.geometry.type === 'Point') {
        features.push({ type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: [b.geometry.coordinates, pte] } })
      }
    }
    return { type: 'FeatureCollection', features }
  }, [buildings, network])

  async function act(action: () => Promise<unknown>, okMessage?: string) {
    setError(null)
    try {
      await action()
      if (okMessage) setToast({ kind: 'ok', text: okMessage, id: Date.now() })
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Errore'
      setError(message)
      setToast({ kind: 'error', text: message, id: Date.now() })
    } finally {
      reloadNetwork()
    }
  }

  const freeEnds = useMemo(
    () =>
      (network?.routes.features ?? []).reduce(
        (n, f) => n + (f.properties.start_node_id === null ? 1 : 0) + (f.properties.end_node_id === null ? 1 : 0),
        0,
      ),
    [network],
  )

  async function reconnect() {
    setError(null)
    try {
      const r = await api.reconnectNetwork(projectId)
      const parts = [
        r.attached && `${r.attached} tratte agganciate ai nodi`,
        r.split && `${r.split} tratte divise su un nodo`,
        r.junctions && `${r.junctions} pozzetti aggiunti dove due tratte si toccavano senza nodo`,
      ].filter(Boolean)
      const text =
        (parts.length === 0 ? 'Nessuna tratta da ricollegare.' : `${parts.join(', ')}.`) +
        (r.free_ends > 0 ? ` Restano ${r.free_ends} estremi liberi (cerchietti rossi): mettici un nodo o allungali fino a un nodo.` : '')
      setToast({ kind: 'ok', text, id: Date.now() })
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Errore'
      setError(message)
      setToast({ kind: 'error', text: message, id: Date.now() })
    } finally {
      reloadNetwork()
    }
  }

  const selectedNode = useMemo(
    () => (selection?.type === 'node' ? network?.nodes.features.find((f) => f.properties.id === selection.id) : undefined),
    [network, selection],
  )
  const selectedRoute = useMemo(
    () => (selection?.type === 'route' ? network?.routes.features.find((f) => f.properties.id === selection.id) : undefined),
    [network, selection],
  )
  const selectedCable = useMemo(
    () => (selection?.type === 'cable' ? cables?.features.find((f) => f.properties.id === selection.id) : undefined),
    [cables, selection],
  )
  const nodeCode = (id: number | null) =>
    id === null ? null : (network?.nodes.features.find((f) => f.properties.id === id)?.properties.code ?? `#${id}`)

  const routeLaying = tool.type === 'route' ? tool.laying : null

  function chooseTool(t: Tool) {
    setTool(t)
    if (t.type !== 'select') {
      setSelection(null)
      if (isSmallScreen()) setPanelOpen(false)
    }
  }

  function select(s: Selection) {
    setSelection(s)
    if (s && isSmallScreen()) setPanelOpen(true)
  }

  const handlers = {
    onCreateNode: (kind: NodeKind, coordinates: Coordinate) =>
      act(async () => {
        const node = await api.createNode(projectId, kind, coordinates)
        setSelection({ type: 'node', id: node.properties.id })
        setTool({ type: 'select' })
      }, `${NODE_LABELS[kind]} inserito`),
    onCreateRoute: (coordinates: Coordinate[]) =>
      act(async () => {
        if (!routeLaying) return
        const route = await api.createRoute(projectId, routeLaying, coordinates, roadsAvailable ? roads : undefined)
        setSelection({ type: 'route', id: route.properties.id })
      }, 'Tratta inserita'),
    onCreateCable: (startNodeId: number, endNodeId: number) =>
      act(async () => {
        if (tool.type !== 'cable') return
        const cable = await api.createCable(projectId, startNodeId, endNodeId, tool.fiberCount)
        setSelection({ type: 'cable', id: cable.properties.id })
      }, 'Cavo inserito'),
    onMoveNode: (id: number, coordinates: Coordinate) => act(() => api.updateNode(projectId, id, { coordinates })),
    onReshapeRoute: (id: number, coordinates: Coordinate[]) =>
      act(() => api.updateRoute(projectId, id, { coordinates }), 'Percorso della tratta aggiornato'),
    onSelect: select,
    onCancelTool: () => setTool({ type: 'select' }),
  }

  return (
    <div className="map-page">
      <Header>
        <button className="panel-toggle secondary" onClick={() => setPanelOpen((o) => !o)} aria-expanded={panelOpen}>
          {panelOpen ? '✕ Mappa' : '☰ Pannello'}
        </button>
        <Link to="/" className="back-link" title="Torna all'elenco dei progetti">
          ← Progetti
        </Link>
        {project && <strong className="project-name">{project.name}</strong>}
      </Header>
      {newIncident && (
        <NewIncidentDialog
          projectId={projectId}
          target={newIncident.target}
          label={newIncident.label}
          fiberCount={newIncident.fiberCount}
          coordinates={newIncident.coordinates}
          onImpact={setImpactIds}
          onClose={() => {
            setNewIncident(null)
            setImpactIds([])
          }}
          onCreated={(i) => {
            setNewIncident(null)
            reloadNetwork()
            setIncidentsKey((k) => k + 1)
            setToast({ kind: 'ok', text: `${i.kind === 'guasto' ? 'Guasto segnalato' : 'Intervento registrato'}: ${i.affected_buildings} edifici, ${i.affected_units} UI coinvolti`, id: Date.now() })
          }}
        />
      )}
      {incidentsOpen && (
        <IncidentsDialog
          projectId={projectId}
          incidents={incidents}
          canEdit={canSplice}
          canDelete={canDraw}
          onClose={() => setIncidentsOpen(false)}
          onChanged={() => {
            reloadNetwork()
            setIncidentsKey((k) => k + 1)
          }}
          onShow={(i, ids) => {
            setIncidentsOpen(false)
            setImpactIds(ids)
            if (i.target) select({ type: i.target.type, id: i.target.id })
            const at = i.coordinates ?? incidentPosition(i)
            if (at) setFocus({ coordinates: at, key: Date.now() })
          }}
        />
      )}
      {historyOpen && (
        <HistoryDialog
          projectId={projectId}
          filter={historyOpen === 'all' ? undefined : historyOpen}
          canUndoOthers={canDraw}
          userEmail={user?.email}
          onClose={() => setHistoryOpen(null)}
          onChanged={(text) => {
            reloadNetwork()
            setBuildingsKey((k) => k + 1)
            setToast({ kind: 'ok', text, id: Date.now() })
          }}
        />
      )}
      {statusArea && (
        <AreaStatusDialog
          projectId={projectId}
          area={statusArea}
          onRedraw={() => {
            setStatusArea(null)
            chooseTool({ type: 'area', purpose: 'status' })
          }}
          onClose={() => setStatusArea(null)}
          onDone={(s) => {
            setStatusArea(null)
            reloadNetwork()
            setColorBy('stato')
            localStorage.setItem('ftth.colorBy', 'stato')
            setToast({ kind: 'ok', text: `Stato aggiornato su ${s.nodi + s.tratte + s.cavi} elementi.`, id: Date.now() })
          }}
        />
      )}
      {deleteArea && (
        <AreaDeleteDialog
          projectId={projectId}
          area={deleteArea}
          onRedraw={() => {
            setDeleteArea(null)
            chooseTool({ type: 'area', purpose: 'delete' })
          }}
          onClose={() => setDeleteArea(null)}
          onDeleted={(s) => {
            setDeleteArea(null)
            setSelection(null)
            reloadNetwork()
            if (s.edifici) setBuildingsKey((k) => k + 1)
            const parts = [
              s.nodi && `${s.nodi} nodi`,
              s.tratte && `${s.tratte} tratte`,
              s.cavi + s.cavi_collegati && `${s.cavi + s.cavi_collegati} cavi`,
              s.edifici && `${s.edifici} edifici`,
            ].filter(Boolean)
            setToast({ kind: 'ok', text: `Cancellati: ${parts.join(', ')}.`, id: Date.now() })
          }}
        />
      )}
      {docOpen && project && (
        <DocDialog
          projectId={projectId}
          projectName={project.name}
          area={docArea}
          onRedraw={() => {
            setDocOpen(false)
            setDocArea(null)
            chooseTool({ type: 'area' })
          }}
          onClose={() => {
            setDocOpen(false)
            setDocArea(null)
          }}
        />
      )}
      {spliceNode !== null && (
        <SpliceDialog
          projectId={projectId}
          nodeId={spliceNode}
          readOnly={!canSplice}
          startNewClosure={newClosureOnOpen}
          onClose={() => {
            setSpliceNode(null)
            setNewClosureOnOpen(false)
            reloadNetwork()
          }}
        />
      )}
      {toast && (
        <div key={toast.id} className={`toast ${toast.kind}`} role="status">
          {toast.kind === 'ok' ? '✓ ' : ''}
          {toast.text}
        </div>
      )}
      <div className="map-body">
        <aside className={panelOpen ? 'sidebar open' : 'sidebar'}>
          {error && <p className="error">{error}</p>}
          {project && (
            <>
              <h2>{project.name}</h2>
              <p className="muted">
                {project.municipality ?? 'Comune non indicato'} · {project.status}
              </p>
              <dl className="stats">
                <dt>Edifici</dt>
                <dd>{project.building_count}</dd>
                <dt>Unità immobiliari</dt>
                <dd>{project.unit_count}</dd>
              </dl>
              {canDraw && (
                <>
                  <button className="secondary" onClick={() => setImportOpen(true)}>
                    Importa civici o edifici
                  </button>
                  <button className="secondary" onClick={() => setWfsOpen(true)}>
                    Scarica da WFS (geoportale)
                  </button>
                </>
              )}
              {lastImport && (
                <div className="notice">
                  <p>
                    Importati {lastImport.imported} elementi
                    {lastImport.skipped > 0 && `, scartati ${lastImport.skipped}`}.
                  </p>
                  {lastImport.warnings.map((w) => (
                    <p key={w} className="muted">
                      {w}
                    </p>
                  ))}
                </div>
              )}

              <ReferenceLayersPanel
                layers={referenceLayers}
                onChange={changeReferenceLayer}
                readOnly={!canDraw}
                onDelete={(layer) =>
                  act(async () => {
                    await api.deleteReferenceLayer(projectId, layer.id)
                    setReferenceLayers((all) => all.filter((l) => l.id !== layer.id))
                  }, `Strato ${layer.name} eliminato`)
                }
              />

              <div className="undo-bar">
                {canSplice && (
                  <>
                    <button
                      className="secondary"
                      disabled={!undoState.undo}
                      title={undoState.undo ? `Annulla: ${describeChange(undoState.undo)} (Ctrl/Cmd+Z)` : 'Niente da annullare'}
                      onClick={() => undoRedo(false)}
                    >
                      ↶ Annulla
                    </button>
                    <button
                      className="secondary"
                      disabled={!undoState.redo}
                      title={undoState.redo ? `Ripristina: ${describeChange(undoState.redo)} (Ctrl/Cmd+Maiusc+Z)` : 'Niente da ripristinare'}
                      onClick={() => undoRedo(true)}
                    >
                      ↷ Ripristina
                    </button>
                  </>
                )}
                <button className="secondary" onClick={() => setHistoryOpen('all')}>
                  Storico
                </button>
              </div>

              <button className={`secondary incidents-button ${openIncidents ? 'has-open' : ''}`} onClick={() => setIncidentsOpen(true)}>
                ⚠ Guasti e interventi{openIncidents ? ` (${openIncidents} aperti)` : ''}
              </button>
              <button className="secondary incidents-button" onClick={() => setOtdrOpen((o) => !o)}>
                📍 Ricerca guasto OTDR
              </button>
              {monitor?.enabled && (
                <MonitoringPanel
                  data={monitor}
                  projectId={projectId}
                  canDraw={canDraw}
                  onShowFault={showFault}
                  onShowOnt={(id) => {
                    select({ type: 'node', id })
                    const n = network?.nodes.features.find((f) => f.properties.id === id)
                    if (n) setFocus({ coordinates: n.geometry.coordinates as Coordinate, key: Date.now() })
                  }}
                  onChanged={() => {
                    reloadNetwork()
                    setToast({ kind: 'ok', text: 'ONT abbinati', id: Date.now() })
                  }}
                />
              )}
              {impactIds.length > 0 && (
                <p className="small impact-note">
                  In rosso sulla mappa: {impactIds.length} edifici coinvolti.{' '}
                  <button className="link" onClick={() => setImpactIds([])}>
                    Togli evidenziazione
                  </button>
                </p>
              )}

              <div className="color-by">
                <label className="check">
                  <input
                    type="checkbox"
                    checked={colorBy === 'stato'}
                    onChange={(e) => {
                      const v = e.target.checked ? 'stato' : 'tipo'
                      setColorBy(v)
                      localStorage.setItem('ftth.colorBy', v)
                    }}
                  />
                  Colora nodi, tratte e cavi per stato
                </label>
                {colorBy === 'stato' && <StatusLegend />}
              </div>

              {canDraw ? (
                <>
                  <Toolbar tool={tool} onChange={chooseTool} roads={roadsAvailable ? roads : undefined} onRoadsChange={setRoads} />
                  <div className="reconnect">
                    <button
                      className="secondary"
                      title="Aggancia ai nodi gli estremi liberi delle tratte e divide le tratte che passano sopra un nodo"
                      onClick={() => void reconnect()}
                    >
                      🔗 Ricollega tratte ai nodi
                    </button>
                    {freeEnds > 0 && (
                      <p className="small">
                        {freeEnds === 1 ? '1 estremo di tratta' : `${freeEnds} estremi di tratta`} non agganciati a un nodo (cerchietti
                        rossi sulla mappa): lì i cavi non possono passare.
                      </p>
                    )}
                  </div>
                </>
              ) : (
                <p className="notice small">
                  Accesso in {canSplice ? 'manutenzione: puoi modificare cartelle, giunzioni, note dei nodi e stato di nodi, tratte e cavi' : 'sola consultazione'}.
                </p>
              )}

              {selectedNode && (
                <StatusField
                  key={`ns${selectedNode.properties.id}-${networkKey}`}
                  value={selectedNode.properties.status}
                  disabled={!canSplice}
                  onChange={(status) => act(() => api.updateNode(projectId, selectedNode.properties.id, { status }), 'Stato aggiornato')}
                  onReport={canSplice ? () => setNewIncident({ target: { node_id: selectedNode.properties.id }, label: selectedNode.properties.code ?? 'nodo' }) : undefined}
                  onHistory={() => setHistoryOpen({ table: 'nodes', pk: selectedNode.properties.id, label: selectedNode.properties.code ?? 'questo nodo' })}
                />
              )}
              {selectedNode && (
                <NodePanel
                  key={`n${selectedNode.properties.id}-${networkKey}`}
                  node={selectedNode}
                  routeCount={
                    network!.routes.features.filter(
                      (r) => r.properties.start_node_id === selectedNode.properties.id || r.properties.end_node_id === selectedNode.properties.id,
                    ).length
                  }
                  readOnly={!canDraw}
                  canEditNotes={canSplice}
                  onSave={(changes) => act(() => api.updateNode(projectId, selectedNode.properties.id, changes), 'Modifiche salvate')}
                  onDelete={() =>
                    act(async () => {
                      await api.deleteNode(projectId, selectedNode.properties.id)
                      setSelection(null)
                    })
                  }
                >
                  {CLOSURE_HOSTS.includes(selectedNode.properties.kind) && (
                    <div className="closure-box">
                      {(selectedNode.properties.closures ?? 0) > 0 ? (
                        <p className="small">
                          <span className="closure-dot" /> Contiene{' '}
                          {selectedNode.properties.closures === 1 ? 'una muffola' : `${selectedNode.properties.closures} muffole`}.
                        </p>
                      ) : (
                        canSplice && (
                          <button
                            className="secondary"
                            title="Apre la finestra per dare nome, modello e cartelle alla muffola da mettere nel nodo"
                            onClick={() => {
                              setNewClosureOnOpen(true)
                              setSpliceNode(selectedNode.properties.id)
                            }}
                          >
                            + Metti una muffola
                          </button>
                        )
                      )}
                    </div>
                  )}
                  <button className="splice-open" title="Apre le giunzioni: cavo a sinistra, muffola e splitter al centro, cavo a destra" onClick={() => setSpliceNode(selectedNode.properties.id)}>
                    {CLOSURE_HOSTS.includes(selectedNode.properties.kind) ? 'Giunzioni, muffole e ODF' : 'Giunzioni e ODF'}
                  </button>
                  {monitor?.enabled && selectedNode.properties.kind === 'ont' && (
                    <OntMonitorSection
                      key={`mo${selectedNode.properties.id}-${networkKey}`}
                      projectId={projectId}
                      nodeId={selectedNode.properties.id}
                      serial={(selectedNode.properties.attributes.acs_serial as string | undefined) ?? null}
                      info={monitor.onts?.find((o) => o.node_id === selectedNode.properties.id)}
                      canDraw={canDraw}
                      onSave={(serial) => {
                        const { acs_serial: _old, ...rest } = selectedNode.properties.attributes
                        return act(async () => {
                          await api.updateNode(projectId, selectedNode.properties.id, { attributes: serial ? { ...rest, acs_serial: serial } : rest })
                          setMonitorKey((k) => k + 1)
                        }, 'Seriale salvato')
                      }}
                    />
                  )}
                  {monitor?.enabled && selectedNode.properties.kind === 'pop' && (
                    <PopMonitorSection
                      key={`mp${selectedNode.properties.id}-${networkKey}`}
                      projectId={projectId}
                      oltId={(selectedNode.properties.attributes.acs_olt_id as string | undefined) ?? null}
                      info={monitor.olts?.find((o) => o.node_id === selectedNode.properties.id)}
                      canDraw={canDraw}
                      onSave={(oltId) => {
                        const { acs_olt_id: _old, ...rest } = selectedNode.properties.attributes
                        return act(async () => {
                          await api.updateNode(projectId, selectedNode.properties.id, { attributes: oltId ? { ...rest, acs_olt_id: oltId } : rest })
                          setMonitorKey((k) => k + 1)
                        }, 'OLT collegata')
                      }}
                    />
                  )}
                  <fieldset className="plain" disabled={!canDraw}>
                  <SplittersSection
                    nodeId={selectedNode.properties.id}
                    nodeKind={selectedNode.properties.kind}
                    hasClosure={(selectedNode.properties.closures ?? 0) > 0}
                    splitters={splitters}
                    oltPorts={oltPorts}
                    onAdd={(ratio) => act(() => api.createSplitter(projectId, selectedNode.properties.id, ratio))}
                    onDelete={(id) => act(() => api.deleteSplitter(projectId, id))}
                    onFeed={(id, source) =>
                      act(() => (source ? api.setSplitterInput(projectId, id, source) : api.clearSplitterInput(projectId, id)))
                    }
                  />
                  </fieldset>
                </NodePanel>
              )}
              {selectedNode && (
                <Attachments key={`na${selectedNode.properties.id}`} projectId={projectId} targetType="node" targetId={selectedNode.properties.id} />
              )}
              {selectedCable && (
                <StatusField
                  value={selectedCable.properties.status}
                  disabled={!canSplice}
                  onChange={(status) => act(() => api.updateCable(projectId, selectedCable.properties.id, { status }), 'Stato aggiornato')}
                  onReport={canSplice ? () => setNewIncident({ target: { cable_id: selectedCable.properties.id }, label: selectedCable.properties.code, fiberCount: selectedCable.properties.fiber_count }) : undefined}
                  onHistory={() => setHistoryOpen({ table: 'cables', pk: selectedCable.properties.id, label: selectedCable.properties.code })}
                />
              )}
              {selectedCable && (
                <fieldset className="plain" disabled={!canDraw}>
                <CablePanel
                  key={`c${selectedCable.properties.id}-${networkKey}`}
                  cable={selectedCable}
                  onSave={(changes) => act(() => api.updateCable(projectId, selectedCable.properties.id, changes), 'Modifiche salvate')}
                  onDelete={() =>
                    act(async () => {
                      await api.deleteCable(projectId, selectedCable.properties.id)
                      setSelection(null)
                    })
                  }
                />
                </fieldset>
              )}
              {selectedCable && (
                <Attachments key={`ca${selectedCable.properties.id}`} projectId={projectId} targetType="cable" targetId={selectedCable.properties.id} />
              )}
              {selectedBuildingId !== null && <BuildingPanel path={opticalPath} />}
              {selectedRoute && (
                <StatusField
                  value={selectedRoute.properties.status}
                  disabled={!canSplice}
                  onChange={(status) => act(() => api.updateRoute(projectId, selectedRoute.properties.id, { status }), 'Stato aggiornato')}
                  onReport={canSplice ? () => setNewIncident({ target: { route_id: selectedRoute.properties.id }, label: `tratta ${nodeCode(selectedRoute.properties.start_node_id) ?? '?'} – ${nodeCode(selectedRoute.properties.end_node_id) ?? '?'}` }) : undefined}
                  onHistory={() => setHistoryOpen({ table: 'routes', pk: selectedRoute.properties.id, label: 'questa tratta' })}
                />
              )}
              {selectedRoute && (
                <fieldset className="plain" disabled={!canDraw}>
                <RoutePanel
                  key={`r${selectedRoute.properties.id}-${networkKey}`}
                  route={selectedRoute}
                  nodeCode={nodeCode}
                  onSave={(changes) => act(() => api.updateRoute(projectId, selectedRoute.properties.id, changes), 'Modifiche salvate')}
                  onFollowRoads={
                    roadsAvailable && canDraw
                      ? (side, distance) => {
                          const next = { ...roads, side, distance }
                          setRoads(next)
                          return act(
                            () => api.followRoads(projectId, selectedRoute.properties.id, next),
                            side === 'centro' ? 'Tratta riportata al centro della strada' : `Tratta agganciata al lato ${side} della strada`,
                          )
                        }
                      : undefined
                  }
                  onSplitEvery={
                    canDraw
                      ? (n) =>
                          act(async () => {
                            const r = await api.splitRouteEvery(projectId, selectedRoute.properties.id, n)
                            setSelection({ type: 'route', id: r.routes[0] })
                          }, `Inseriti pozzetti ogni ${n} m`)
                      : undefined
                  }
                  roadDefaults={{ side: roads.side, distance: roads.distance }}
                  onDelete={() =>
                    act(async () => {
                      await api.deleteRoute(projectId, selectedRoute.properties.id)
                      setSelection(null)
                    })
                  }
                />
                </fieldset>
              )}
              {selectedRoute && (
                <Attachments key={`ra${selectedRoute.properties.id}`} projectId={projectId} targetType="route" targetId={selectedRoute.properties.id} />
              )}

              {canDraw && (
              <AssignBuildings
                onAssign={async (distance, replace) => {
                  setError(null)
                  try {
                    const r = await api.assignBuildings(projectId, distance, replace)
                    setBuildingsKey((k) => k + 1)
                    return [`Assegnati ${r.assigned} edifici.`, ...r.warnings]
                  } catch (err) {
                    return [err instanceof Error ? err.message : 'Errore']
                  }
                }}
              />
              )}

              <ChecksPanel checks={checks} onFocus={focusIssue} />
              {budget && (
                <p className="small budget-legend">
                  <span style={{ color: '#2f9e44' }}>● {budget.summary.ok} entro budget</span>{' '}
                  <span style={{ color: '#e03131' }}>● {budget.summary.fuori_budget} fuori budget</span>{' '}
                  <span style={{ color: '#f08c00' }}>● {budget.summary.incompleti} incompleti o non assegnati</span>
                </p>
              )}
              <div className="row">
                {canDraw && (
                  <button className="secondary" onClick={() => setRulesOpen(true)}>
                    Regole di progetto
                  </button>
                )}
                <button className="secondary" onClick={() => act(() => api.downloadBom(projectId))}>
                  Scarica distinta Excel
                </button>
              </div>
              <ExportSection
                projectId={projectId}
                onDocArea={() => {
                  setDocArea(null)
                  chooseTool({ type: 'area' })
                }}
                onDocAll={() => {
                  setDocArea(null)
                  setDocOpen(true)
                }}
              />

              <SummaryPanel summary={summary} />
            </>
          )}
        </aside>
        <NetworkMap
          buildings={coloredBuildings}
          focus={focus}
          footprints={footprints}
          network={network}
          cables={cables}
          drops={drops}
          bbox={project?.bbox ?? null}
          tool={tool}
          selection={selection}
          area={docArea ?? deleteArea ?? statusArea}
          colorBy={colorBy}
          incidents={incidentMarkers}
          highlightBuildings={impactIds}
          otdrPoint={otdrOpen ? otdrPoint : null}
          monitor={monitorLayer}
          onts={monitor?.enabled ? (monitor.onts ?? []) : null}
          referenceLayers={referenceLayers}
          onViewChange={(bbox) => {
            view.current = bbox
          }}
          onAreaDrawn={(coords) => {
            setTool({ type: 'select' })
            if (tool.type === 'area' && tool.purpose === 'delete') {
              setDeleteArea(coords)
              return
            }
            if (tool.type === 'area' && tool.purpose === 'status') {
              setStatusArea(coords)
              return
            }
            setDocArea(coords)
            setDocOpen(true)
          }}
          {...handlers}
          readOnly={!canDraw}
          projectId={projectId}
          splitters={splitters}
        >
          {otdrOpen && (
            <OtdrDialog
              projectId={projectId}
              network={network}
              cables={cables}
              initialCableId={selection?.type === 'cable' ? selection.id : undefined}
              buildingId={selectedBuildingId}
              buildingLabel={opticalPath?.address ?? undefined}
              canReport={canSplice}
              onResult={(r) => {
                setOtdrPoint(r?.coordinates ?? null)
                if (r) setFocus({ coordinates: r.coordinates, key: Date.now() })
              }}
              onReport={(r) => {
                const c = cables?.features.find((f) => f.properties.id === r.cable_id)
                if (c) setNewIncident({ target: { cable_id: c.properties.id }, label: c.properties.code, fiberCount: c.properties.fiber_count, coordinates: r.coordinates })
              }}
              onClose={() => {
                setOtdrOpen(false)
                setOtdrPoint(null)
              }}
            />
          )}
        </NetworkMap>
      </div>
      {rulesOpen && (
        <RulesDialog
          projectId={projectId}
          onClose={() => setRulesOpen(false)}
          onSaved={() => {
            setRulesOpen(false)
            setRulesKey((k) => k + 1)
          }}
        />
      )}
      {wfsOpen && project && (
        <WfsDialog
          projectId={project.id}
          getView={() => view.current}
          onClose={() => setWfsOpen(false)}
          onLayer={(layer, warning) => {
            setWfsOpen(false)
            setReferenceKey((k) => k + 1)
            setToast({ kind: 'ok', text: warning ?? `Scaricato lo strato ${layer.name}: ${layer.feature_count} elementi`, id: Date.now() })
          }}
          onBuildings={(result) => {
            setWfsOpen(false)
            setLastImport(result)
            setBuildingsKey((k) => k + 1)
          }}
        />
      )}
      {importOpen && project && (
        <ImportDialog
          projectId={project.id}
          hasBuildings={project.building_count > 0}
          onClose={() => setImportOpen(false)}
          onImported={(result) => {
            setImportOpen(false)
            setLastImport(result)
            setBuildingsKey((k) => k + 1)
          }}
        />
      )}
    </div>
  )
}
