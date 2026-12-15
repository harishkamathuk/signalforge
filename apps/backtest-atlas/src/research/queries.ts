import { queryOptions } from '@tanstack/react-query';
import { fixtureProvider } from './provider';
import type { ResearchProvider } from './types';

// The only provider binding. A future local adapter can replace this without
// changing presentation components or inventing a remote production endpoint.
export const researchProvider: ResearchProvider = fixtureProvider;
export const workspaceQuery = (studyId: string) => queryOptions({
  queryKey: ['research', 'workspace', studyId],
  staleTime: Infinity,
  queryFn: async () => {
    const [studies, status] = await Promise.all([researchProvider.listStudies(), researchProvider.getServiceStatus()]);
    const [decisions, inventories] = await Promise.all([
      researchProvider.listDecisions(studyId),
      researchProvider.getInventory(studyId),
    ]);
    return { studies, status, decisions, inventories };
  },
});
