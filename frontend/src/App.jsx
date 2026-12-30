import { RouterProvider } from "react-router-dom";
import { AuthProvider } from "./context/AuthContext";
import { ChatProvider } from "./context/ChatContext";
import { router } from "./router";
import { useAuth } from "./hooks/useAuth";

function AuthenticatedApp() {
  const { isAuthenticated } = useAuth();
  if (!isAuthenticated) {
    return <RouterProvider router={router} />;
  }
  return (
    <ChatProvider>
      <RouterProvider router={router} />
    </ChatProvider>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <AuthenticatedApp />
    </AuthProvider>
  );
}
