/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { HideOutline, ShowOutline } from "@makeplane/propel/icons";
import { useState } from "react";
import { Tooltip } from "@plane/propel/tooltip";
import { cn } from "@plane/utils";
import { useNoAutofill } from "./no-autofill";

type TPasswordInputProps = {
  id: string;
  name?: string;
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  className?: string;
  showToggle?: boolean;
  error?: boolean;
  autoComplete?: React.HTMLInputAutoCompleteAttribute;
  required?: boolean;
  minLength?: number;
  disabled?: boolean;
  "aria-invalid"?: React.AriaAttributes["aria-invalid"];
  "aria-label"?: string;
  "aria-describedby"?: string;
  toggleLabels?: { show: string; hide: string };
  /** Never prefill or suggest saved passwords (e.g. a password set for someone else). */
  noAutofill?: boolean;
};

export function PasswordInput({
  id,
  name,
  value,
  onChange,
  placeholder = "Enter your password",
  className,
  showToggle = true,
  error = false,
  autoComplete = "off",
  required = false,
  minLength,
  disabled = false,
  "aria-invalid": ariaInvalid,
  "aria-label": ariaLabel,
  "aria-describedby": ariaDescribedBy,
  toggleLabels = { show: "Show password", hide: "Hide password" },
  noAutofill = false,
}: TPasswordInputProps) {
  const [showPassword, setShowPassword] = useState(false);
  const guard = useNoAutofill();
  return (
    <div className="relative" dir="ltr" data-password-field>
      <input
        dir="ltr"
        id={id}
        name={name}
        aria-invalid={ariaInvalid}
        aria-label={ariaLabel}
        aria-describedby={ariaDescribedBy}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className={cn(
          "w-full rounded-md border bg-surface-1 px-3 py-2 pe-10 text-secondary transition-all duration-200 placeholder:text-placeholder focus:border-transparent focus:ring-2 focus:ring-accent-strong focus:outline-none",
          {
            "border-strong": !error,
            "border-danger-strong": error,
          },
          className
        )}
        placeholder={placeholder}
        {...(noAutofill
          ? {
              ...guard,
              type: guard.type === "text" || showPassword ? "text" : "password",
              "data-secret": String(guard.type === "text" && !showPassword),
            }
          : { autoComplete, type: showPassword ? "text" : "password" })}
        required={required}
        minLength={minLength}
        disabled={disabled}
      />
      {showToggle && (
        <Tooltip tooltipContent={showPassword ? toggleLabels.hide : toggleLabels.show} position="top">
          <button
            type="button"
            aria-controls={id}
            data-password-toggle
            aria-label={showPassword ? toggleLabels.hide : toggleLabels.show}
            aria-pressed={showPassword}
            disabled={disabled}
            onClick={() => setShowPassword(!showPassword)}
            className="absolute inset-y-0 end-0 flex items-center pe-3 text-secondary transition-colors duration-200 hover:text-primary"
          >
            <div className="relative h-4 w-4">
              <ShowOutline
                className={cn(
                  "absolute inset-0 h-4 w-4 transition-all duration-300 ease-in-out",
                  showPassword ? "scale-75 rotate-12 opacity-0" : "scale-100 rotate-0 opacity-100"
                )}
              />
              <HideOutline
                className={cn(
                  "absolute inset-0 h-4 w-4 transition-all duration-300 ease-in-out",
                  showPassword ? "scale-100 rotate-0 opacity-100" : "scale-75 -rotate-12 opacity-0"
                )}
              />
            </div>
          </button>
        </Tooltip>
      )}
    </div>
  );
}
