/** Picks a plain date with the phone's own calendar. */
import DateTimePicker, { DateTimePickerAndroid } from "@react-native-community/datetimepicker";
import { dayOf } from "@stratum/shared/day";
import { useState } from "react";
import { Platform, View } from "react-native";
import { spoken } from "./days.ts";
import { SPACE, useColors } from "./look.ts";
import { Below, Button, Label, Row } from "./ui.tsx";

interface DateFieldProps {
  label: string;
  value: string | null;
  onChange: (day: string | null) => void;
  /** Whether it can be emptied. */
  clears?: boolean;
  latest?: string;
  disabled?: boolean;
}

export function DateField({ label, value, onChange, clears, latest, disabled }: DateFieldProps) {
  const colors = useColors();
  const [open, setOpen] = useState(false);
  // At noon, no change of the clocks turns it into the day beside it
  const at = (day: string) => new Date(`${day}T12:00:00`);
  const [picked, setPicked] = useState(() => (value ? at(value) : new Date()));
  const limit = latest ? { maximumDate: at(latest) } : {};
  const pick = () => {
    const now = value ? at(value) : new Date();
    setPicked(now);
    if (Platform.OS !== "android") return setOpen(true);
    DateTimePickerAndroid.open({
      value: now,
      mode: "date",
      ...limit,
      onChange: (e, day) => e.type === "set" && day && onChange(dayOf(day)),
    });
  };
  const said = value ? spoken(value) : "No date";
  return (
    <View style={{ gap: SPACE.hair }}>
      <Label>{label}</Label>
      <Row>
        <Button disabled={Boolean(disabled)} label={`${label}: ${said}`} onPress={pick}>
          {said}
        </Button>
        {clears && value && !disabled && (
          <Button
            kind="quiet"
            label={`Clear ${label.toLowerCase()} date`}
            onPress={() => onChange(null)}
          >
            Clear
          </Button>
        )}
      </Row>
      <Below title={label} open={open} onClose={() => setOpen(false)}>
        <DateTimePicker
          value={picked}
          mode="date"
          display="inline"
          accentColor={colors.blueprint}
          {...limit}
          onChange={(_, day) => day && setPicked(day)}
        />
        <Row>
          <Button
            kind="primary"
            onPress={() => {
              setOpen(false);
              onChange(dayOf(picked));
            }}
          >
            Choose this day
          </Button>
        </Row>
      </Below>
    </View>
  );
}
