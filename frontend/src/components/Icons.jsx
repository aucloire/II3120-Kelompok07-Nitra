import React from 'react';

import alert from '../assets/icons/alert.svg';
import arrow from '../assets/icons/arrow.svg';
import beaker from '../assets/icons/beaker.svg';
import bell from '../assets/icons/bell.svg';
import bolt from '../assets/icons/bolt.svg';
import bolt_white from '../assets/icons/bolt-white.svg';
import check from '../assets/icons/check.svg';
import chevron from '../assets/icons/chevron.svg';
import clock from '../assets/icons/clock.svg';
import drop from '../assets/icons/drop.svg';
import edit from '../assets/icons/edit.svg';
import eye from '../assets/icons/eye.svg';
import eye_off from '../assets/icons/eye-off.svg';
import info from '../assets/icons/info.svg';
import lock from '../assets/icons/lock.svg';
import plus from '../assets/icons/plus.svg';
import power from '../assets/icons/power.svg';
import refresh from '../assets/icons/refresh.svg';
import sliders from '../assets/icons/sliders.svg';
import thermometer from '../assets/icons/thermometer.svg';
import user from '../assets/icons/user.svg';
import waves from '../assets/icons/waves.svg';
import x from '../assets/icons/x.svg';

const icons = {
  'alert': alert,
  'arrow': arrow,
  'beaker': beaker,
  'bell': bell,
  'bolt': bolt,
  'bolt-white': bolt_white,
  'check': check,
  'chevron': chevron,
  'clock': clock,
  'drop': drop,
  'edit': edit,
  'eye': eye,
  'eye-off': eye_off,
  'info': info,
  'lock': lock,
  'plus': plus,
  'power': power,
  'refresh': refresh,
  'sliders': sliders,
  'thermometer': thermometer,
  'user': user,
  'waves': waves,
  'x': x,
};

export default function Icon({ name, size = 16, className = '' }) {
  return <img className={`nitra-icon ${className}`} src={icons[name] || icons.info} width={size} height={size} alt="" aria-hidden="true" draggable={false} />;
}
