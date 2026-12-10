import { useEffect, useState } from "react";
import { KeyRound, Loader2, Mail, Save, User, X } from "lucide-react";
import { updateUserProfile } from "../api.js";

export default function ProfileModal({ isOpen, user, onClose, onProfileUpdated }) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [showPasswordFields, setShowPasswordFields] = useState(false);
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [error, setError] = useState("");
  const [isSaving, setIsSaving] = useState(false);

  useEffect(() => {
    if (isOpen && user) {
      setName(user.name || "");
      setEmail(user.email || "");
      setShowPasswordFields(false);
      setCurrentPassword("");
      setNewPassword("");
      setError("");
    }
  }, [isOpen, user]);

  useEffect(() => {
    if (!isOpen) return undefined;
    const onKeyDown = (event) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen || !user) {
    return null;
  }

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");

    const cleanName = name.trim();
    const cleanEmail = email.trim();

    if (cleanName.length < 2) {
      setError("Name must be at least 2 characters.");
      return;
    }
    if (!cleanEmail) {
      setError("Email address is required.");
      return;
    }
    if (showPasswordFields && (currentPassword || newPassword)) {
      if (!currentPassword) {
        setError("Enter your current password to change it.");
        return;
      }
      if (newPassword.length < 8) {
        setError("New password must be at least 8 characters.");
        return;
      }
    }

    setIsSaving(true);
    try {
      const data = await updateUserProfile({
        name: cleanName,
        email: cleanEmail,
        currentPassword: showPasswordFields ? currentPassword : "",
        newPassword: showPasswordFields ? newPassword : "",
      });
      onProfileUpdated(data.user);
      onClose();
    } catch (err) {
      setError(err.message || "Could not update profile.");
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div
      className="auth-modal-backdrop"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="Edit user profile"
    >
      <div
        className="auth-modal-card"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="auth-modal-header">
          <div>
            <h2>Account Details</h2>
            <p>Update your display name, email address, or password.</p>
          </div>
          <button
            type="button"
            className="sidebar-close-btn"
            onClick={onClose}
            aria-label="Close profile dialog"
          >
            <X size={16} />
          </button>
        </div>

        <form className="auth-form" onSubmit={handleSubmit}>
          <label className="auth-field">
            <span>Full Name</span>
            <div className="auth-input-wrap">
              <User size={15} aria-hidden="true" />
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                autoComplete="name"
                required
              />
            </div>
          </label>

          <label className="auth-field">
            <span>Email Address</span>
            <div className="auth-input-wrap">
              <Mail size={15} aria-hidden="true" />
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                autoComplete="email"
                required
              />
            </div>
          </label>

          <button
            type="button"
            className="profile-pw-toggle"
            onClick={() => {
              setShowPasswordFields((prev) => !prev);
              setCurrentPassword("");
              setNewPassword("");
              setError("");
            }}
          >
            <KeyRound size={14} aria-hidden="true" />
            <span>
              {showPasswordFields
                ? "Cancel Password Change"
                : "Change Password (Optional)"}
            </span>
          </button>

          {showPasswordFields && (
            <div className="profile-pw-box">
              <label className="auth-field">
                <span>Current Password</span>
                <div className="auth-input-wrap">
                  <KeyRound size={15} aria-hidden="true" />
                  <input
                    type="password"
                    value={currentPassword}
                    onChange={(e) => setCurrentPassword(e.target.value)}
                    placeholder="Enter current password"
                    autoComplete="current-password"
                  />
                </div>
              </label>

              <label className="auth-field">
                <span>New Password</span>
                <div className="auth-input-wrap">
                  <KeyRound size={15} aria-hidden="true" />
                  <input
                    type="password"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    placeholder="Minimum 8 characters"
                    autoComplete="new-password"
                  />
                </div>
              </label>
            </div>
          )}

          {error && (
            <div className="auth-error" role="alert">
              {error}
            </div>
          )}

          <button
            type="submit"
            className="auth-submit-btn"
            disabled={isSaving}
          >
            {isSaving ? (
              <>
                <Loader2 size={16} className="spin-icon" aria-hidden="true" />
                <span>Saving changes...</span>
              </>
            ) : (
              <>
                <Save size={15} aria-hidden="true" />
                <span>Save Changes</span>
              </>
            )}
          </button>
        </form>
      </div>
    </div>
  );
}
