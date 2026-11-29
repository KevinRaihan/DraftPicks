import { useEffect, useState } from 'react'
import ConsoleApp from './ConsoleApp'
import { fetchHeroes } from './api'

/*
 * The console, with the hero role map it needs.
 *
 * Lives beside ConsoleApp rather than in main.jsx so the entry point exports
 * nothing but the mount call: a file mixing a component with side effects
 * breaks fast refresh, and the rule that says so is worth keeping enforced.
 */
export default function Root() {
  const [roles, setRoles] = useState({})

  useEffect(() => {
    fetchHeroes().then(({ data }) => {
      if (!data) return
      // Heroes with no recorded role stay absent from this map, so the
      // interface renders "no role data" rather than inventing a lane.
      const map = {}
      for (const hero of data.heroes) if (hero.role) map[hero.name] = hero.role
      setRoles(map)
    })
  }, [])

  return <ConsoleApp roles={roles} />
}
