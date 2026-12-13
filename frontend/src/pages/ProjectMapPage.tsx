import { useEffect, useMemo, useState } from 'react'
import { useParams } from 'react-router-dom'
import { api, type FeatureCollection, type ImportResult, type Project } from '../api'
import Header from '../components/Header'
import ImportDialog from '../components/ImportDialog'
import NetworkMap from '../components/NetworkMap'
import { NodePanel, RoutePanel } from '../components/SelectionPanel'
import SummaryPanel from '../components/SummaryPanel'
import Toolbar from '../components/Toolbar'
import type { Coordinate, Network, NetworkSummary, NodeKind, Selection, Tool } from '../network'

export default function ProjectMapPage() {
  const projectId = Number(useParams().id)
  const [project, setProject] = useState<Project | null>(null)
  const [buildings, setBuildings] = useState<FeatureCollection | null>(null)
  const [footprints, setFootprints] = useState<FeatureCollection | null>(null)
  const [network, setNetwork] = useState<Network | null>(null)
  const [summary, setSummary] = useState<NetworkSummary | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [importOpen, setImportOpen] = useState(false)
  const [lastImport, setLastImport] = useState<ImportResult | null>(null)
  const [tool, setTool] = useState<Tool>({ type: 'select' })
  const [selection, setSelection] = useState<Selection>(null)
  const [buildingsKey, setBuildingsKey] = useState(0)
  const [networkKey, setNetworkKey] = useState(0)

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
    Promise.all([api.network(projectId), api.networkSummary(projectId)])
      .then(([n, s]) => {
        if (cancelled) return
        setNetwork(n)
        setSummary(s)
      })
      .catch((err: Error) => !cancelled && setError(err.message))
    return () => {
      cancelled = true
    }
  }, [projectId, networkKey])

  const reloadNetwork = () => setNetworkKey((k) => k + 1)

  async function act(action: () => Promise<unknown>) {
    setError(null)
    try {
      await action()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Errore')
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
  const nodeCode = (id: number | null) =>
    id === null ? null : (network?.nodes.features.find((f) => f.properties.id === id)?.properties.code ?? `#${id}`)

  const routeLaying = tool.type === 'route' ? tool.laying : null

  function chooseTool(t: Tool) {
    setTool(t)
    if (t.type !== 'select') setSelection(null)
  }

  const handlers = {
    onCreateNode: (kind: NodeKind, coordinates: Coordinate) =>
      act(async () => {
        const node = await api.createNode(projectId, kind, coordinates)
        setSelection({ type: 'node', id: node.properties.id })
        setTool({ type: 'select' })
      }),
    onCreateRoute: (coordinates: Coordinate[]) =>
      act(async () => {
        if (!routeLaying) return
        const route = await api.createRoute(projectId, routeLaying, coordinates)
        setSelection({ type: 'route', id: route.properties.id })
      }),
    onMoveNode: (id: number, coordinates: Coordinate) => act(() => api.updateNode(projectId, id, { coordinates })),
    onSelect: setSelection,
    onCancelTool: () => setTool({ type: 'select' }),
  }

  return (
    <div className="map-page">
      <Header>{project && <strong>{project.name}</strong>}</Header>
      <div className="map-body">
        <aside className="sidebar">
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
              <button className="secondary" onClick={() => setImportOpen(true)}>
                Importa civici o edifici
              </button>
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

              <Toolbar tool={tool} onChange={chooseTool} />

              {selectedNode && (
                <NodePanel
                  key={`n${selectedNode.properties.id}-${networkKey}`}
                  node={selectedNode}
                  routeCount={
                    network!.routes.features.filter(
                      (r) => r.properties.start_node_id === selectedNode.properties.id || r.properties.end_node_id === selectedNode.properties.id,
                    ).length
                  }
                  onSave={(changes) => act(() => api.updateNode(projectId, selectedNode.properties.id, changes))}
                  onDelete={() =>
                    act(async () => {
                      await api.deleteNode(projectId, selectedNode.properties.id)
                      setSelection(null)
                    })
                  }
                />
              )}
              {selectedRoute && (
                <RoutePanel
                  key={`r${selectedRoute.properties.id}-${networkKey}`}
                  route={selectedRoute}
                  nodeCode={nodeCode}
                  onSave={(changes) => act(() => api.updateRoute(projectId, selectedRoute.properties.id, changes))}
                  onDelete={() =>
                    act(async () => {
                      await api.deleteRoute(projectId, selectedRoute.properties.id)
                      setSelection(null)
                    })
                  }
                />
              )}

              <SummaryPanel summary={summary} />
            </>
          )}
        </aside>
        <NetworkMap
          buildings={buildings}
          footprints={footprints}
          network={network}
          bbox={project?.bbox ?? null}
          tool={tool}
          selection={selection}
          {...handlers}
        />
      </div>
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
