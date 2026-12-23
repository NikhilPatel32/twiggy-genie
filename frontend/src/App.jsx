import {
  Routes,
  Route,
  Navigate,
} from "react-router-dom";

import AuthPage from "./pages/AuthPage.jsx";

import Workspace from "./layouts/Workspace.jsx";

import {
  useAuth,
} from "./context/authContext.js";

export default function App() {
  const {
    isAuthenticated,
    token,
  } = useAuth();

  return (
    <Routes>

      <Route
        path="/login"
        element={
          isAuthenticated
            ? <Navigate to="/" replace />
            : <AuthPage key="login" />
        }
      />

      <Route
        path="/signup"
        element={
          isAuthenticated
            ? <Navigate to="/" replace />
            : <AuthPage
                key="signup"
                signup
              />
        }
      />

      <Route
        path="/*"
        element={
          isAuthenticated
            ? <Workspace key={token} />
            : <Navigate
                to="/login"
                replace
              />
        }
      />

    </Routes>
  );
}