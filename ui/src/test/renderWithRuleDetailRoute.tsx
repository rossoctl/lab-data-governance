import { Routes, Route } from 'react-router-dom';
import type { ReactElement } from 'react';
import { renderWithProviders } from './renderWithProviders';
import { RiskRuleDetailPage } from '../pages/risk/RiskRuleDetailPage';

/** Render `ui` beside the real rule detail route, so clicking a rule link lands on the detail page. */
export function renderWithRuleDetailRoute(ui: ReactElement) {
  return renderWithProviders(
    <Routes>
      <Route path="/risk/rules/:ruleId" element={<RiskRuleDetailPage />} />
      <Route path="*" element={ui} />
    </Routes>,
    { route: '/start' },
  );
}
