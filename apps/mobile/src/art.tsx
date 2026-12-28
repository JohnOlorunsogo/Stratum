/** Shared glass-strata art rendered for React Native with react-native-svg. */
import {
  CORE_HEIGHT,
  CORE_WIDTH,
  type CoreLayers,
  layoutSlabs,
  MARK_PATHS,
  SLAB_CX,
  slabPaths,
} from "@stratum/shared/core-shape";
import { GLYPHS, type GlyphName } from "@stratum/shared/glyphs";
import { initialsOf } from "@stratum/shared/initials";
import { useEffect, useId, useRef, useState } from "react";
import {
  AccessibilityInfo,
  Animated,
  Easing,
  Image,
  StyleSheet,
  Text,
  useColorScheme,
  View,
} from "react-native";
import Svg, { Defs, Ellipse, G, LinearGradient, Path, Stop } from "react-native-svg";
import { RADIUS, STRONG, useColors } from "./look.ts";
import { MOBILE_SCENES, type MobileSceneName } from "./scenes.gen.ts";

export type { CoreLayers, GlyphName, MobileSceneName };

/** Two-tone architectural glyph: tinted back plate behind a 1.6-unit front line. */
export function Glyph({
  name,
  size = 22,
  color,
  plateColor,
  plateOpacity = 0.16,
}: {
  name: GlyphName;
  size?: number;
  color?: string;
  plateColor?: string;
  plateOpacity?: number;
}) {
  const colors = useColors();
  const spec = GLYPHS[name];
  const ink = color ?? colors.ink2;
  const plate = plateColor ?? colors.accent;

  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden accessible={false}>
      {spec.plate ? <Path d={spec.plate} fill={plate} fillOpacity={plateOpacity} /> : null}
      {spec.front.map((d) => (
        <Path
          key={d}
          d={d}
          stroke={ink}
          strokeWidth={1.6}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      ))}
    </Svg>
  );
}

/** Three-stratum brand mark: cobalt under sea under amber. */
export function Mark({ size = 26 }: { size?: number }) {
  return (
    <Svg width={size} height={size} viewBox="0 0 26 26" aria-hidden accessible={false}>
      {MARK_PATHS.map((p) => (
        <Path key={p.d} d={p.d} fill={p.fill} fillOpacity={p.opacity} />
      ))}
    </Svg>
  );
}

/** Four isometric glass slabs representing plan, time, budget and approval. */
export function Core({
  size = 180,
  layers,
  settle = false,
}: {
  size?: number;
  layers?: CoreLayers;
  /** Settles the four slabs in once when shown on sign-in. */
  settle?: boolean;
}) {
  const colors = useColors();
  const uid = useId().replace(/:/g, "");
  const rimId = `${uid}-rim`;
  const height = Math.round((size * CORE_HEIGHT) / CORE_WIDTH);
  const { slabs, shadowCy, shadowRy } = layoutSlabs(layers);
  const [reduced, setReduced] = useState(false);
  const offsets = useRef(slabs.map(() => new Animated.Value(settle ? -14 : 0))).current;

  useEffect(() => {
    if (!settle) return;
    let alive = true;
    void AccessibilityInfo.isReduceMotionEnabled()
      .then((on) => {
        if (!alive) return;
        setReduced(on);
        if (on) {
          for (const v of offsets) v.setValue(0);
          return;
        }
        Animated.stagger(
          60,
          offsets.map((v) =>
            Animated.timing(v, {
              toValue: 0,
              duration: 420,
              easing: Easing.bezier(0.23, 1, 0.32, 1),
              useNativeDriver: true,
            }),
          ),
        ).start();
      })
      .catch(() => {
        for (const v of offsets) v.setValue(0);
      });
    return () => {
      alive = false;
    };
  }, [offsets, settle]);

  if (settle && !reduced) {
    return (
      <View style={{ width: size, height }} aria-hidden accessible={false}>
        {size >= 64 ? (
          <Svg
            width={size}
            height={height}
            viewBox={`0 0 ${CORE_WIDTH} ${CORE_HEIGHT}`}
            style={StyleSheet.absoluteFill}
            aria-hidden
            accessible={false}
          >
            <Ellipse
              cx={SLAB_CX}
              cy={shadowCy}
              rx={142}
              ry={shadowRy}
              fill="#12234a"
              opacity={0.12}
            />
          </Svg>
        ) : null}
        {slabs.map((slab, index) => {
          const [, body, deep] = slab.colors;
          const { topFace, leftFace, rightFace, frontEdge } = slabPaths(slab.cy, slab.t);
          const sGrad = `${uid}-s-${slab.key}`;
          const sRim = `${uid}-r-${slab.key}`;
          return (
            <Animated.View
              key={slab.key}
              style={[
                StyleSheet.absoluteFill,
                { transform: [{ translateY: offsets[index] ?? 0 }] },
              ]}
              aria-hidden
              accessible={false}
            >
              <Svg
                width={size}
                height={height}
                viewBox={`0 0 ${CORE_WIDTH} ${CORE_HEIGHT}`}
                aria-hidden
                accessible={false}
              >
                <Defs>
                  <LinearGradient id={sRim} x1="0" y1="0" x2="1" y2="1">
                    <Stop stopColor="#ffffff" stopOpacity={0.95} />
                    <Stop offset="0.5" stopColor="#ffffff" stopOpacity={0.1} />
                    <Stop offset="1" stopColor="#ffffff" stopOpacity={0.55} />
                  </LinearGradient>
                  <LinearGradient id={sGrad} x1="0" y1="0" x2="1" y2="1">
                    <Stop stopColor={slab.colors[0]} />
                    <Stop offset="1" stopColor={slab.colors[1]} />
                  </LinearGradient>
                </Defs>
                <G opacity={slab.opacity} strokeLinejoin="round">
                  <Path d={leftFace} fill={body} stroke={body} strokeWidth={6} />
                  <Path d={rightFace} fill={deep} stroke={deep} strokeWidth={6} />
                  <Path
                    d={topFace}
                    fill={`url(#${sGrad})`}
                    stroke={`url(#${sRim})`}
                    strokeWidth={3}
                  />
                  <Path
                    d={frontEdge}
                    fill="none"
                    stroke="#ffffff"
                    strokeOpacity={0.55}
                    strokeWidth={2}
                  />
                </G>
              </Svg>
            </Animated.View>
          );
        })}
      </View>
    );
  }

  return (
    <Svg
      width={size}
      height={height}
      viewBox={`0 0 ${CORE_WIDTH} ${CORE_HEIGHT}`}
      aria-hidden
      accessible={false}
    >
      <Defs>
        <LinearGradient id={rimId} x1="0" y1="0" x2="1" y2="1">
          <Stop stopColor="#ffffff" stopOpacity={0.95} />
          <Stop offset="0.5" stopColor="#ffffff" stopOpacity={0.1} />
          <Stop offset="1" stopColor="#ffffff" stopOpacity={0.55} />
        </LinearGradient>
        {slabs.map((slab) => (
          <LinearGradient key={slab.key} id={`${uid}-${slab.key}`} x1="0" y1="0" x2="1" y2="1">
            <Stop stopColor={slab.colors[0]} />
            <Stop offset="1" stopColor={slab.colors[1]} />
          </LinearGradient>
        ))}
      </Defs>
      {size >= 64 ? (
        <Ellipse cx={SLAB_CX} cy={shadowCy} rx={142} ry={shadowRy} fill="#12234a" opacity={0.12} />
      ) : null}
      {slabs.map((slab) => {
        const [, body, deep] = slab.colors;
        const { topFace, leftFace, rightFace, frontEdge } = slabPaths(slab.cy, slab.t);
        if (slab.ghost) {
          return (
            <G key={slab.key} strokeLinejoin="round">
              <Path
                d={leftFace}
                fill={body}
                fillOpacity={0.18}
                stroke={colors.lineControl}
                strokeOpacity={0.6}
                strokeWidth={1.6}
              />
              <Path
                d={rightFace}
                fill={deep}
                fillOpacity={0.18}
                stroke={colors.lineControl}
                strokeOpacity={0.6}
                strokeWidth={1.6}
              />
              <Path
                d={topFace}
                fill={`url(#${uid}-${slab.key})`}
                fillOpacity={0.18}
                stroke={colors.lineControl}
                strokeOpacity={0.6}
                strokeWidth={1.6}
              />
            </G>
          );
        }
        return (
          <G key={slab.key} opacity={slab.opacity} strokeLinejoin="round">
            <Path d={leftFace} fill={body} stroke={body} strokeWidth={6} />
            <Path d={rightFace} fill={deep} stroke={deep} strokeWidth={6} />
            <Path
              d={topFace}
              fill={`url(#${uid}-${slab.key})`}
              stroke={`url(#${rimId})`}
              strokeWidth={3}
            />
            <Path d={frontEdge} fill="none" stroke="#ffffff" strokeOpacity={0.55} strokeWidth={2} />
          </G>
        );
      })}
    </Svg>
  );
}

/** A person's or organization's initials on a uniform rounded glass tile. */
interface FaceProps {
  name: string;
  size?: 24 | 26 | 30 | 40;
  /** Its address. Without one, their initials. */
  picture?: string | null | undefined;
}

export function Face({ name, size = 30, picture }: FaceProps) {
  const colors = useColors();
  const radius = size >= 40 ? RADIUS.card : size >= 30 ? RADIUS.control : 7;
  const fontSize = size >= 40 ? 15 : size >= 30 ? 12 : 10;
  return (
    <View
      aria-hidden
      accessible={false}
      style={{
        width: size,
        height: size,
        borderRadius: radius,
        backgroundColor: colors.accentWash,
        borderWidth: 1,
        borderColor: colors.line,
        alignItems: "center",
        justifyContent: "center",
        overflow: "hidden",
      }}
    >
      {picture ? (
        <Image source={{ uri: picture }} style={{ width: size, height: size }} />
      ) : (
        <Text
          allowFontScaling={false}
          style={{
            color: colors.accent,
            fontFamily: STRONG,
            fontSize,
            letterSpacing: 0.3,
          }}
        >
          {initialsOf(name)}
        </Text>
      )}
    </View>
  );
}

export function hasScene(name: MobileSceneName): boolean {
  return MOBILE_SCENES[name] !== undefined;
}

/** Theme-aware WebP scene illustration bundled from packages/ui/src/art/scenes. */
export function Scene({
  name,
  width,
  height,
}: {
  name: MobileSceneName;
  width: number;
  height: number;
}) {
  const pair = MOBILE_SCENES[name];
  const dark = useColorScheme() === "dark";
  if (!pair) return null;
  return (
    <Image
      source={dark ? pair.dark : pair.light}
      style={{ width, height }}
      resizeMode="contain"
      accessible={false}
      aria-hidden
    />
  );
}
