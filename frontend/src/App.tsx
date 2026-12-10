import { useEffect, useState } from 'react'
import { CompaniesTab } from './tabs/CompaniesTab'
import { FiltersTab } from './tabs/FiltersTab'
import { HomeTab } from './tabs/HomeTab'

const TABS = [
  ['home', 'Home'],
  ['companies', 'Companies'],
  ['filters', 'Filters'],
] as const
type Tab = (typeof TABS)[number][0]

function tabFromHash(): Tab {
  const hash = location.hash.slice(1)
  return TABS.find(([id]) => id === hash)?.[0] ?? 'home'
}

function App() {
  const [tab, setTab] = useState(tabFromHash)
  const [jobsVersion, setJobsVersion] = useState(0) // bumped when filters or companies change
  // spots in the header that the Home tab draws its search, status and refresh into
  const [searchSlot, setSearchSlot] = useState<HTMLElement | null>(null)
  const [statusSlot, setStatusSlot] = useState<HTMLElement | null>(null)
  const [refreshSlot, setRefreshSlot] = useState<HTMLElement | null>(null)

  useEffect(() => {
    const onHashChange = () => setTab(tabFromHash())
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])

  // every tab stays mounted (just hidden), so each keeps its sorting and filters
  return (
    <>
      <header>
        <h1>ATS Mesh</h1>
        <nav aria-label="Main">
          <ul>
            {TABS.map(([id, label]) => (
              <li key={id}>
                <a href={'#' + id} aria-current={tab === id ? 'page' : undefined}>
                  {label}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <div className="header-search" ref={setSearchSlot} />
        <div className="header-status" ref={setStatusSlot} />
        <div className="header-refresh" ref={setRefreshSlot} />
      </header>

      <main>
        <section className="home" hidden={tab !== 'home'}>
          <HomeTab
            jobsVersion={jobsVersion}
            visible={tab === 'home'}
            slots={{ search: searchSlot, status: statusSlot, refresh: refreshSlot }}
          />
        </section>
        <section className="companies" hidden={tab !== 'companies'}>
          <CompaniesTab visible={tab === 'companies'} onChanged={() => setJobsVersion((v) => v + 1)} />
        </section>
        <section className="filters" hidden={tab !== 'filters'}>
          <FiltersTab visible={tab === 'filters'} onChanged={() => setJobsVersion((v) => v + 1)} />
        </section>
      </main>

      <footer>
        <p>&copy; 2026 ATS Mesh</p>
      </footer>
    </>
  )
}

export default App
