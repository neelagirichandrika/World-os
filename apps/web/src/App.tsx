import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Home } from "./screens/Home";
import { ExplorerScreen } from "./screens/explorer/ExplorerScreen";
import { ManageScreen } from "./screens/manage/ManageScreen";
import { SimulationScreen } from "./screens/simulate/SimulationScreen";
import { Shell } from "./ui/Shell";
import { Empty } from "./ui/primitives";
import { Compass } from "lucide-react";

const queryClient = new QueryClient({
  defaultOptions: { queries: { refetchOnWindowFocus: false, staleTime: 15_000, retry: 1 } },
});

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <Routes>
          <Route element={<Shell />}>
            <Route index element={<Home />} />
            <Route path="worlds/:worldId" element={<ExplorerScreen />} />
            <Route path="worlds/:worldId/simulate" element={<SimulationScreen />} />
            <Route path="worlds/:worldId/manage" element={<ManageScreen />} />
            <Route
              path="*"
              element={
                <Empty icon={Compass} title="Page not found">
                  That address does not exist in WORLDOS.
                </Empty>
              }
            />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
