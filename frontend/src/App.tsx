import { useEffect, useState } from 'react'
import { AddTab } from './tabs/AddTab'
import { FiltersTab } from './tabs/FiltersTab'
import { HomeTab } from './tabs/HomeTab'

const TABS = [
  ['home', 'Home'],
  ['add', 'Add'],
  ['filters', 'Filters'],
] as const
type Tab = (typeof TABS)[number][0]

function tabFromHash(): Tab {
  const hash = location.hash.slice(1)
  return TABS.find(([id]) => id === hash)?.[0] ?? 'home'
}

function App() {
  const [tab, setTab] = useState(tabFromHash)
  const [jobsVersion, setJobsVersion] = useState(0) // bumped when the filters change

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
      </header>

      <main>
        <section className="home" hidden={tab !== 'home'}>
          <HomeTab jobsVersion={jobsVersion} visible={tab === 'home'} />
        </section>
        <section hidden={tab !== 'add'}>
          <AddTab />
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
